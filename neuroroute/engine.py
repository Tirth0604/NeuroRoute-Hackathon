"""Plan, validate and execute typed request graphs under a shared budget."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from itertools import product

from .calibration import Calibration
from .components import (
    CITATION,
    STOP,
    Component,
    Facts,
    Output,
    ProviderUsage,
    analyze,
    is_tool_request,
    requested_modality,
    requested_tool,
)
from .relevance import relevant_answer, requirements

PROFILES = {
    "speed": (0.50, 0.55, 0.65),
    "balanced": (0.23, 0.25, 0.72),
    "quality": (0.08, 0.07, 0.80),
}


@dataclass(frozen=True)
class Budget:
    timeout_ms: int = 8000
    units: int = 32
    tokens: int = 2048
    models: int = 3
    tools: int = 2
    revisions: int = 2


@dataclass(frozen=True)
class Node:
    id: str
    parents: tuple[str, ...] = ()


Graph = tuple[Node, ...]
History = dict[tuple[str, str], tuple[float, float]]
Outcome = dict[str, object]
Event = Callable[[Outcome], None]


@dataclass
class Ledger:
    budget: Budget
    start: float = field(default_factory=time.monotonic)
    units: int = 0
    models: int = 0
    tools: int = 0
    tokens: int = 0
    cost_usd: float = 0.0

    def charge(self, component: Component, tokens: int) -> None:
        self.tokens += tokens
        self.cost_usd += tokens * component.usd_per_1k_tokens / 1000

    def remaining_ms(self) -> float:
        return max(0, self.budget.timeout_ms - (time.monotonic() - self.start) * 1000)

    def fits(self, components: list[Component]) -> bool:
        calls = sum(component.family == "model" for component in components)
        return (
            self.units + sum(component.units for component in components)
            <= self.budget.units
            and self.models + calls <= self.budget.models
            and self.tools + sum(component.family == "tool" for component in components)
            <= self.budget.tools
            and (not calls or self.tokens + 64 <= self.budget.tokens)
            and self.remaining_ms() > 0
        )

    def reserve(self, component: Component) -> None:
        if not self.fits([component]):
            raise ValueError("budget_exhausted")
        self.units += component.units
        self.models += component.family == "model"
        self.tools += component.family == "tool"

    def usage(self) -> dict[str, int | float]:
        return {
            "units": self.units,
            "models": self.models,
            "tools": self.tools,
            "tokens": self.tokens,
            "elapsed_ms": round((time.monotonic() - self.start) * 1000, 3),
            "estimated_api_cost_usd": round(self.cost_usd, 8),
        }


def validate(graph: Graph, registry: dict[str, Component], facts: Facts) -> None:
    nodes = {node.id: node for node in graph}
    if not graph or len(nodes) != len(graph):
        raise ValueError("duplicate_or_empty_graph")
    available: set[str] = set()
    for node in graph:
        if node.id not in registry or any(
            parent not in nodes for parent in node.parents
        ):
            raise ValueError("missing_component_or_dependency")
        component = registry[node.id]
        if (
            tuple(registry[parent].output for parent in node.parents)
            != component.inputs
        ):
            raise ValueError("invalid_contract")
        if component.family == "tool" and component.output not in facts.required:
            raise ValueError("unauthorized_tool")
        if any(parent not in available for parent in node.parents):
            raise ValueError("cyclic_or_unordered_graph")
        available.add(node.id)
    if registry[graph[-1].id].output != "answer":
        raise ValueError("no_terminal_answer")


def candidates(facts: Facts, registry: dict[str, Component]) -> list[Graph]:
    graphs = []

    def resolve(kind: str, required: set[str], visited: set[str]) -> list[Graph]:
        result = []
        for component in registry.values():
            if component.output != kind or component.id in visited:
                continue
            needs = (
                component.inputs
                if component.requirements is None
                else component.requirements
            )
            if kind == "answer" and required != set(needs):
                continue
            options = [
                resolve(kind, set(), visited | {component.id})
                for kind in component.inputs
            ]
            for branches in product(*options):
                nodes = tuple(
                    dict.fromkeys(node for branch in branches for node in branch)
                )
                result.append(
                    (
                        *nodes,
                        Node(component.id, tuple(branch[-1].id for branch in branches)),
                    )
                )
        return result

    for graph in resolve("answer", set(facts.required), set()):
        validate(graph, registry, facts)
        graphs.append(graph)
    return graphs


def paths(graph: Graph) -> dict[str, Graph]:
    result: dict[str, Graph] = {}
    for node in graph:
        result[node.id] = tuple(
            dict.fromkeys(
                [ancestor for parent in node.parents for ancestor in result[parent]]
                + [node]
            )
        )
    return result


def select(
    options: list[Graph],
    registry: dict[str, Component],
    ledger: Ledger,
    facts: Facts,
    profile: str,
    cached: dict[Graph, Output],
    history: History,
    extra_compute_weight: float = 0.0,
    cascade: bool = False,
) -> tuple[Graph, float, dict[str, float | int | str]] | None:
    speed, cost, _ = PROFILES[profile]
    ranked = []
    rejected = 0
    for graph in options:
        provenance = paths(graph)
        pending = [node for node in graph if provenance[node.id] not in cached]
        components = [registry[node.id] for node in pending]
        if not ledger.fits(components):
            rejected += 1
            continue
        elapsed: dict[str, float] = {}
        reliability = []
        for node in graph:
            component = registry[node.id]
            latency, success = history.get(
                (facts.task, node.id), (component.latency_ms, 1.0)
            )
            elapsed[node.id] = max(
                (elapsed[parent] for parent in node.parents), default=0
            )
            if node in pending:
                elapsed[node.id] += latency
            reliability.append(success)
        estimate = elapsed[graph[-1].id]
        if estimate > ledger.remaining_ms():
            rejected += 1
            continue
        quality = registry[graph[-1].id].quality
        if registry[graph[-1].id].family == "model" and quality < 0.8:
            quality -= 0.15 * facts.complexity
        if facts.required == ("evidence",):
            quality += 0.2 * (registry[graph[0].id].quality - 0.75)
        risk = (1 - min(reliability)) * (0.5 if facts.sensitive else 0.25)
        latency_penalty = speed * estimate / max(1, ledger.remaining_ms())
        units = sum(item.units for item in components)
        compute_penalty = (
            (cost + extra_compute_weight) * units / max(1, ledger.budget.units)
        )
        utility = quality - latency_penalty - risk - compute_penalty
        ranked.append(
            (
                graph,
                utility,
                quality,
                estimate,
                latency_penalty,
                risk,
                units,
                compute_penalty,
            )
        )
    if not ranked:
        return None
    if facts.complexity >= 0.3 and not cascade:
        # A complex request goes to the strongest model the budget can still
        # afford. Latency and compute then only choose between that model and
        # graphs that need no model at all.
        strongest = max(
            (
                registry[item[0][-1].id].quality
                for item in ranked
                if registry[item[0][-1].id].family == "model"
            ),
            default=0.0,
        )
        ranked = [
            item
            for item in ranked
            if registry[item[0][-1].id].family != "model"
            or registry[item[0][-1].id].quality >= strongest
        ]
    best = max(ranked, key=lambda item: item[1])
    strategy = "utility"
    if cascade:
        # Start an easy open-ended request on the cheapest model when the budget
        # also covers a self-check and one stronger model to escalate to.
        models = sorted(
            (item for item in ranked if registry[item[0][-1].id].family == "model"),
            key=lambda item: item[6],
        )
        for item in models[:1]:
            first = registry[item[0][-1].id]
            stronger = [
                other
                for other in models
                if registry[other[0][-1].id].quality > first.quality
            ]
            if stronger and ledger.fits(
                [registry[node.id] for node in item[0]]
                + [first]
                + [registry[node.id] for node in stronger[0][0]]
            ):
                best, strategy = item, "cascade"
    graph, utility, quality, estimate, latency, risk, units, compute = best
    return (
        graph,
        utility,
        {
            "profile": profile,
            "quality_prior": round(quality, 4),
            "estimated_latency_ms": round(estimate, 3),
            "latency_penalty": round(latency, 4),
            "risk_penalty": round(risk, 4),
            "compute_units": units,
            "compute_penalty": round(compute, 4),
            "strategy": strategy,
            "feasible_candidates": len(ranked),
            "budget_rejections": rejected,
            "history_observations": sum(
                (facts.task, node.id) in history for node in graph
            ),
        },
    )


async def execute(
    graph: Graph,
    registry: dict[str, Component],
    ledger: Ledger,
    facts: Facts,
    cache: dict[Graph, Output],
    emit: Event,
) -> Output | None:
    provenance = paths(graph)
    pending = {node.id: node for node in graph}
    resolved: dict[str, Output] = {}

    async def run(node: Node, token_share: int) -> Output | None:
        component = registry[node.id]
        if provenance[node.id] in cache:
            emit({"event": "node", "component": node.id, "status": "reused"})
            return cache[provenance[node.id]]
        start = time.monotonic()
        emit({"event": "node", "component": node.id, "status": "running"})
        status = "succeeded"
        output = None
        provider_usage = ProviderUsage()
        recorded_usage = False
        try:
            ledger.reserve(component)
            timeout = min(component.timeout, ledger.remaining_ms() / 1000)
            max_output = min(384, max(1, (ledger.budget.tokens - ledger.tokens) // 3))
            deps = tuple(resolved[parent] for parent in node.parents)
            candidate = await asyncio.wait_for(
                component.run(
                    replace(
                        facts,
                        remaining_tokens=token_share,
                        provider_usage=provider_usage,
                    ),
                    deps,
                    max_output,
                    timeout,
                ),
                timeout,
            )
            if candidate.kind != component.output or candidate.tokens < 0:
                raise ValueError("invalid_output_contract")
            ledger.charge(component, candidate.tokens)
            recorded_usage = True
            if ledger.tokens > ledger.budget.tokens:
                raise ValueError("token_budget_exceeded")
            output = candidate
            cache[provenance[node.id]] = candidate
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except asyncio.TimeoutError:
            status = "timed_out"
        except (ArithmeticError, ValueError, OSError, KeyError, IndexError, TypeError):
            status = "failed"
        finally:
            if not recorded_usage:
                ledger.charge(component, provider_usage.reserved_tokens)
            emit(
                {
                    "event": "node",
                    "component": node.id,
                    "status": status,
                    "elapsed_ms": round((time.monotonic() - start) * 1000, 3),
                }
            )
        return output

    while pending:
        ready = [
            node for node in pending.values() if set(node.parents) <= resolved.keys()
        ][:4]
        model_ready = [node for node in ready if registry[node.id].family == "model"]
        if len(model_ready) > 1:
            ready = [
                node
                for node in ready
                if node == model_ready[0] or node not in model_ready
            ]
        if not ready:
            break
        remaining = max(0, ledger.budget.tokens - ledger.tokens)
        tasks = [asyncio.create_task(run(node, remaining)) for node in ready]
        try:
            results = await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        for node, result in zip(ready, results, strict=True):
            del pending[node.id]
            if result is not None:
                resolved[node.id] = result
    return resolved.get(graph[-1].id)


def quotes_match_sources(answer: str, evidence: tuple[Output, ...]) -> bool:
    chunks = {}
    for retrieved in evidence:
        for line in retrieved.text.splitlines():
            match = CITATION.match(line)
            if match:
                chunks[match[1]] = " ".join(line[match.end() :].split())
    lines = answer.strip().splitlines()
    for line in lines:
        match = CITATION.match(line.strip())
        if match is None:
            return False
        quote = " ".join(line.strip()[match.end() :].split())
        source = chunks.get(match[1], "")
        if not quote or f" {quote} " not in f" {source} ":
            return False
    return bool(lines)


TERMS = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def agreement(first: str, second: str, structured: bool = False) -> float:
    """Share of the shorter answer's content words that the other answer repeats."""

    def terms(text: str) -> set[str]:
        if structured:
            try:
                value = json.loads(text)
            except ValueError:
                value = None
            if isinstance(value, dict):
                text = str(value.get("answer", ""))
        return {word for word in TERMS.findall(text.lower()) if word not in STOP}

    left, right = terms(first), terms(second)
    if not left or not right:
        return 0.0
    return len(left & right) / min(len(left), len(right))


async def self_check(
    component: Component,
    facts: Facts,
    first: Output,
    ledger: Ledger,
    emit: Event,
) -> float | None:
    """Sample the same model again and score agreement with its first answer."""
    start = time.monotonic()
    usage = ProviderUsage()
    recorded = False
    status = "failed"
    score = None
    emit({"event": "self_check", "component": component.id, "status": "running"})
    try:
        ledger.reserve(component)
        timeout = min(component.timeout, ledger.remaining_ms() / 1000)
        remaining = max(0, ledger.budget.tokens - ledger.tokens)
        second = await asyncio.wait_for(
            component.run(
                replace(
                    facts, sample=1, remaining_tokens=remaining, provider_usage=usage
                ),
                (),
                min(384, max(1, remaining // 3)),
                timeout,
            ),
            timeout,
        )
        if second.kind != "answer" or second.tokens < 0:
            raise ValueError("invalid_output_contract")
        ledger.charge(component, second.tokens)
        recorded = True
        score = agreement(first.text, second.text, facts.structured)
        status = "succeeded"
    except asyncio.TimeoutError:
        status = "timed_out"
    except (ArithmeticError, ValueError, OSError, KeyError, IndexError, TypeError):
        status = "failed"
    finally:
        if not recorded:
            ledger.charge(component, usage.reserved_tokens)
        emit(
            {
                "event": "self_check",
                "component": component.id,
                "status": status,
                "agreement": None if score is None else round(score, 4),
                "elapsed_ms": round((time.monotonic() - start) * 1000, 3),
            }
        )
    return score


def verify(
    output: Output, facts: Facts, grounding: tuple[Output, ...] | None = None
) -> tuple[float | None, list[str]]:
    answer = output.text
    if not answer.strip():
        return 0, ["empty_answer"]
    if facts.structured:
        try:
            value = json.loads(output.text)
        except ValueError:
            return 0, ["invalid_json"]
        if (
            not isinstance(value, dict)
            or not isinstance(value.get("answer"), str)
            or not value["answer"].strip()
        ):
            return 0, ["invalid_answer_schema"]
        answer = value["answer"]
    if facts.sensitive:
        return 0, ["independent_verification_unavailable"]
    if facts.required == ("evidence",):
        cited = set(CITATION.findall(answer))
        if not cited or not cited <= set(output.sources):
            return 0, ["invalid_citations"]
        if not set(CITATION.findall(facts.text)) <= cited:
            return 0, ["requested_source_missing"]
        if output.verification_issue:
            return 0, [output.verification_issue]
        if output.score < 0.23:
            return 0.45, ["weak_retrieval_match"]
        if grounding is not None and not quotes_match_sources(answer, grounding):
            return 0, ["citation_quote_mismatch"]
        if (clauses := requirements(facts.text)) and not relevant_answer(
            answer, clauses
        ):
            return 0, ["answer_relevance_insufficient"]
        return min(0.96, 0.69 + output.score / 2), []
    if facts.task == "vision":
        return None, ["visual_answer_correctness_unverified"]
    if facts.task in ("image", "audio"):
        return None, ["recognition_correctness_unverified"]
    if facts.required:
        return 1, []
    return None, ["answer_correctness_unverified"]


class Engine:
    def __init__(
        self,
        registry: dict[str, Component],
        history: History | None = None,
        calibration: Calibration | dict[str, Calibration] | None = None,
    ) -> None:
        self.registry = registry
        self.history = {} if history is None else history
        self.calibrations = (
            {calibration.task: calibration}
            if isinstance(calibration, Calibration)
            else calibration or {}
        )

    async def infer(
        self,
        text: str,
        profile: str = "balanced",
        budget: Budget = Budget(),
        modality: str | None = None,
        emit: Event | None = None,
        id: str | None = None,
        policy: str = "dynamic",
        attachment: bytes | None = None,
        *,
        use_history: bool = True,
    ) -> Outcome:
        run_id = id or uuid.uuid4().hex
        ledger = Ledger(budget)
        facts = analyze(text)
        modality = modality or requested_modality(text)
        trace: list[Outcome] = []
        revisions: list[Outcome] = []
        cache: dict[Graph, Output] = {}
        verification: Outcome = {}
        planner_ms = 0.0
        attempt_usage: tuple[int, float, int] | None = None
        history = self.history if use_history else {}
        exhausted: set[str] = set()

        def record(event: Outcome) -> None:
            trace.append(event)
            if emit:
                emit(event)

        def close_attempt() -> None:
            nonlocal attempt_usage
            if attempt_usage is not None:
                revision, start, models = attempt_usage
                record(
                    {
                        "event": "attempt_finished",
                        "revision": revision,
                        "attempt_elapsed_ms": round(
                            (time.monotonic() - start) * 1000, 3
                        ),
                        "model_calls": ledger.models - models,
                    }
                )
                attempt_usage = None

        def finish(status: str, reason: str, answer: Output | None = None) -> Outcome:
            close_attempt()
            record({"event": "termination", "status": status, "reason": reason})
            return {
                "id": run_id,
                "task": facts.task,
                "domain": "media" if modality != "text" else facts.domain,
                "modality": modality,
                "complexity": facts.complexity,
                "routing": {
                    "method": facts.router,
                    "confidence": facts.route_confidence,
                },
                "status": status,
                "reason": reason,
                "answer": answer.text if answer else None,
                "sources": answer.sources if answer else (),
                "usage": ledger.usage(),
                "graphs": revisions,
                "verification": verification,
                "trace": trace,
                "planning_ms": round(planner_ms, 3),
            }

        if modality != "text":
            if not any(
                item.output == modality and modality in item.modalities
                for item in self.registry.values()
            ):
                return finish("unsupported", "modality_unavailable")
            if attachment is None:
                return finish("unsupported", "attachment_required")
            facts = replace(
                facts, task=modality, required=(modality,), attachment=attachment
            )
        if facts.sensitive:
            return finish("abstained", "independent_verification_unavailable")
        prefer_light = profile == "auto" and facts.task == "general"
        if profile == "auto":
            profile = (
                "speed"
                if facts.task in ("general", "arithmetic", "lookup")
                else "quality"
            )
        options = candidates(facts, self.registry)
        if modality == "text" and policy in ("light", "strong"):
            options = [
                (Node(item.id),)
                for item in self.registry.values()
                if item.family == "model"
                and item.output == "answer"
                and not item.inputs
            ]
            baseline_facts = replace(facts, required=())
            for graph in options:
                validate(graph, self.registry, baseline_facts)
            options = sorted(
                options,
                key=lambda g: self.registry[g[-1].id].units,
                reverse=policy == "strong",
            )[:1]
        elif policy == "full":
            # Fixed maximal pipeline: always the most expensive eligible graph.
            options = sorted(
                options,
                key=lambda g: sum(self.registry[node.id].units for node in g),
                reverse=True,
            )[:1]
        elif policy == "static":
            options = sorted(
                options,
                key=lambda g: self.registry[g[-1].id].units,
                reverse=facts.complexity >= 0.3,
            )[:1]
        count = budget.revisions + 1 if policy == "dynamic" else 1
        cascade = (
            policy == "dynamic"
            and modality == "text"
            and facts.task == "general"
            and not facts.required
        )
        for attempt in range(count):
            close_attempt()
            start = time.monotonic()
            selection = select(
                options,
                self.registry,
                ledger,
                facts,
                profile,
                cache,
                history,
                extra_compute_weight=0.30 if prefer_light else 0,
                cascade=cascade and attempt == 0,
            )
            planner_ms += (time.monotonic() - start) * 1000
            if selection is None:
                return finish(
                    "abstained",
                    "no_feasible_graph"
                    if options
                    else "no_matching_evidence"
                    if exhausted
                    else "no_eligible_graph",
                )
            graph, utility, rationale = selection
            options.remove(graph)
            if attempt:
                record({"event": "replan", "attempt": attempt})
            revision: Outcome = {
                "event": "graph",
                "revision": attempt,
                "utility": round(utility, 4),
                "rationale": rationale,
                "nodes": [
                    {
                        **asdict(node),
                        **(
                            {"model_name": name}
                            if (name := self.registry[node.id].model_name)
                            else {}
                        ),
                    }
                    for node in graph
                ],
            }
            revisions.append(revision)
            attempt_usage = attempt, start, ledger.models
            record(revision)
            output = await execute(graph, self.registry, ledger, facts, cache, record)
            # A retriever that matched nothing means every retriever on the same
            # index will too, so stop paying for graphs that depend on it.
            provenance = paths(graph)
            for node in graph:
                index = self.registry[node.id].retrieval_index
                found = cache.get(provenance[node.id])
                if index and found is not None and not found.sources:
                    exhausted.add(index)
            if exhausted:
                options = [
                    option
                    for option in options
                    if not any(
                        self.registry[node.id].retrieval_index in exhausted
                        for node in option
                    )
                ]
            if output is None:
                continue
            grounding = None
            if (
                facts.required == ("evidence",)
                and self.registry[graph[-1].id].family == "model"
            ):
                grounding = tuple(
                    cache[provenance[parent]] for parent in graph[-1].parents
                )
            confidence, checks = verify(output, facts, grounding)
            if (
                modality == "text"
                and policy in ("light", "strong")
                and output.text.strip()
            ):
                return finish("accepted", "fixed_model_baseline", output)
            if policy == "dynamic-unverified":
                verification = {"event": "verification", "status": "skipped"}
                record(verification)
                return finish("accepted", "verification_disabled", output)
            if is_tool_request(output.text):
                command = (
                    requested_tool(facts.text, output.text)
                    if not facts.required and modality == "text"
                    else None
                )
                if command is None or policy != "dynamic":
                    return finish("abstained", "tool_request_not_authorized")
                if attempt + 1 == count:
                    return finish("abstained", "tool_revision_budget_exhausted")
                facts = analyze(command)
                options = candidates(facts, self.registry)
                cache.clear()
                record(
                    {
                        "event": "tool_escalation",
                        "reason": "missing_tool",
                        "task": facts.task,
                    }
                )
                continue
            terminal = self.registry[graph[-1].id]
            method = None
            stronger = [
                option
                for option in options
                if self.registry[option[-1].id].family == "model"
                and self.registry[option[-1].id].quality > terminal.quality
            ]
            if (
                policy == "dynamic"
                and confidence is None
                and checks == ["answer_correctness_unverified"]
                and terminal.family == "model"
                and not terminal.inputs
                and attempt + 1 < count
                and stronger
            ):
                cheapest = [
                    self.registry[node.id]
                    for node in min(
                        stronger,
                        key=lambda g: sum(self.registry[n.id].units for n in g),
                    )
                ]
                score = None
                if output.token_confidence is not None and ledger.fits(cheapest):
                    # The provider's token probabilities cost no extra model call.
                    method, score = "token_confidence", output.token_confidence
                    record(
                        {
                            "event": "self_check",
                            "component": terminal.id,
                            "status": "succeeded",
                            "method": method,
                            "token_confidence": round(score, 4),
                        }
                    )
                elif output.token_confidence is None and ledger.fits(
                    [terminal, *cheapest]
                ):
                    score = await self_check(terminal, facts, output, ledger, record)
                    method = None if score is None else "self_consistency"
                if score is not None:
                    confidence = score
                    checks = [] if score >= PROFILES[profile][2] else [f"{method}_low"]
                    if checks:
                        # Escalate only to a model with a higher quality prior.
                        options = stronger
            accepted = confidence is None or confidence >= PROFILES[profile][2]
            verification = {
                "event": "verification",
                "status": ("unverified" if confidence is None else "passed")
                if accepted
                else "failed",
                "confidence": round(confidence, 4) if confidence is not None else None,
                "checks": checks,
                "next_action": "accept"
                if accepted
                else "replan"
                if attempt + 1 < count and options
                else "abstain",
                "sources": output.sources,
            }
            if method:
                verification["method"] = method
            if output.semantic_entailment is not None:
                verification["semantic_entailment"] = round(
                    output.semantic_entailment, 4
                )
                semantic_calibration = self.calibrations.get("semantic_entailment")
                if output.semantic_claims == 1 and semantic_calibration is not None:
                    probability = semantic_calibration.predict(
                        "semantic_entailment", output.semantic_entailment
                    )
                    if probability is not None:
                        verification["calibrated_entailment_probability"] = round(
                            probability, 4
                        )
            lexical_calibration = self.calibrations.get(facts.task)
            if (
                accepted
                and confidence is not None
                and lexical_calibration is not None
                and graph[0].id in ("retrieve", "retrieve-wide")
                and graph[-1].id == "extract-evidence"
            ):
                probability = lexical_calibration.predict(facts.task, confidence)
                if probability is not None:
                    verification["calibrated_probability"] = round(probability, 4)
            record(verification)
            if accepted:
                return finish(
                    "accepted",
                    "answer_released_unverified"
                    if confidence is None
                    else "verification_threshold_met",
                    output,
                )
        reason = (
            "revision_budget_exhausted"
            if policy == "dynamic" and options
            else "execution_or_verification_failed"
        )
        return finish("abstained", reason)
