"""Plan, validate and execute typed request graphs under a shared budget."""

from __future__ import annotations

import asyncio
import json
import math
import random
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from itertools import product

from .answerability import FULL, NONE, grade
from .calibration import Calibration
from .components import (
    CITATION,
    MODEL_TIERS,
    STOP,
    Component,
    Facts,
    Output,
    ProviderUsage,
    analyze,
    is_tool_request,
    key_terms,
    requested_modality,
    requested_tool,
    stem,
)
from .health import ProviderHealth
from .learning import (
    Weights,
    answer_signals,
    arm,
    plans,
    predict,
    same_answer,
    signals,
)
from .reasoning import final_number, repair
from .relevance import relevant_answer, requirements

PROFILES = {
    "speed": (0.50, 0.55, 0.65),
    "balanced": (0.23, 0.25, 0.72),
    "quality": (0.08, 0.07, 0.80),
}


# A first answer with lower token confidence is passed on to a stronger model.
# Set on 160 development questions, see docs/adr/ADR-014.md.
ESCALATE_BELOW = {"speed": 0.70, "balanced": 0.90, "quality": 0.95}
# Longer questions are rarely answered well by a smaller model, so trying it
# first costs more than it saves.
SHORT_QUESTION = 10

# Failures that say something about the provider. Running out of the caller's
# time or tokens, a cancellation and bad tool input do not.
PROVIDER_FAILURES = frozenset({"connection", "timeout", "invalid_response"})
BUDGET_ERRORS = frozenset(
    {"budget_exhausted", "input_token_budget_exceeded", "token_budget_exceeded"}
)
# Saved success rate below which a model is not the first choice for hard requests.
MIN_RELIABILITY = 0.5
# Evidence must contain this share of the question's distinctive words.
# A question with two parts needs evidence for both.
MIN_COVERAGE = 0.45
MIN_COVERAGE_TWO_PARTS = 0.6
# The passage shares the question's words, but nothing shows that it answers it.
RELATED_PASSAGE = "related_passage_may_not_answer"
# Open-ended answers with a lower mean token probability are never released.
RELEASE_FLOOR = 0.3
# Lowest quality prior of a model that starts easy requests outside the speed profile.
START_QUALITY = 0.9
# Lowest quality prior of a model that may judge whether a passage answers.
JUDGE_QUALITY = 0.95
# A worked solution takes about this many times a model's usual latency.
STEPS_TIME = 2
# Share of the remaining time kept back for a fallback model.
FALLBACK_SHARE = 0.15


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
class Candidate:
    """An open-ended answer that may still be released if escalation fails."""

    output: Output
    verification: Outcome
    estimate: float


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
    cascade: bool = False,
    direct: bool = False,
    health: ProviderHealth | None = None,
    learned: Weights | None = None,
    rng: random.Random | None = None,
) -> tuple[Graph, float, dict[str, object]] | None:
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
        typical: dict[str, float] = {}
        reliability = []
        for node in graph:
            component = registry[node.id]
            latency, success = history.get(
                (facts.task, node.id), (component.latency_ms, 1.0)
            )
            elapsed[node.id] = max(
                (elapsed[parent] for parent in node.parents), default=0
            )
            typical[node.id] = max(
                (typical[parent] for parent in node.parents), default=0
            )
            if node in pending:
                elapsed[node.id] += latency
                # One slow call must not rule a component out for good, so
                # feasibility uses the prior when the saved average is worse.
                typical[node.id] += min(latency, component.latency_ms)
            reliability.append(success)
        estimate = elapsed[graph[-1].id]
        if typical[graph[-1].id] > ledger.remaining_ms():
            rejected += 1
            continue
        estimate = min(estimate, ledger.remaining_ms())
        quality = registry[graph[-1].id].quality
        if registry[graph[-1].id].family == "model" and quality < 0.8:
            quality -= 0.15 * facts.complexity
        if facts.required == ("evidence",):
            quality += 0.2 * (registry[graph[0].id].quality - 0.75)
        risk = (1 - min(reliability)) * (0.5 if facts.sensitive else 0.25)
        latency_penalty = speed * estimate / max(1, ledger.remaining_ms())
        units = sum(item.units for item in components)
        compute_penalty = cost * units / max(1, ledger.budget.units)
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
    if not facts.required and not cascade and (facts.complexity >= 0.3 or direct):
        # A complex or long open request goes to the strongest model the budget can still
        # afford. Latency and compute then only choose between that model and
        # graphs that need no model at all.
        def dependable(graph: Graph) -> bool:
            component = registry[graph[-1].id]
            _, success = history.get((facts.task, component.id), (0.0, 1.0))
            return success >= MIN_RELIABILITY or (
                health is not None and health.reprobe_due(component.provider)
            )

        strongest = max(
            (
                registry[item[0][-1].id].quality
                for item in ranked
                if registry[item[0][-1].id].family == "model" and dependable(item[0])
            ),
            default=0.0,
        )
        ranked = [
            item
            for item in ranked
            if registry[item[0][-1].id].family != "model"
            or not strongest
            or (registry[item[0][-1].id].quality >= strongest and dependable(item[0]))
        ]
    if facts.required == ("evidence",) and profile != "quality":
        # A quoted source can be checked and costs no model call, so it comes
        # before a written answer however much time is left.
        quoted = [item for item in ranked if registry[item[0][-1].id].family != "model"]
        ranked = quoted or ranked
    best = max(ranked, key=lambda item: item[1])
    strategy = "utility"
    compared = None
    if cascade:
        # Pick where an easy open request starts. The smallest model's confidence
        # barely predicts whether it is right, so only the speed profile starts
        # there. The others start on the first capable model and escalate from it.
        models = sorted(
            (item for item in ranked if registry[item[0][-1].id].family == "model"),
            key=lambda item: item[6],
        )
        capable = [
            item for item in models if registry[item[0][-1].id].quality >= START_QUALITY
        ]
        start_small = profile == "speed" or not capable
        for item in (models if start_small else capable)[:1]:
            first = registry[item[0][-1].id]
            stronger = [
                other
                for other in models
                if registry[other[0][-1].id].quality > first.quality
            ]
            # The smallest model also needs room for a second sample, in case the
            # provider reports no token probabilities.
            check = [first] if start_small else []
            if stronger and ledger.fits(
                [registry[node.id] for node in item[0]]
                + check
                + [registry[node.id] for node in stronger[0][0]]
            ):
                best, strategy = item, "cascade"
                second = registry[stronger[0][0][-1].id]
                compared = plans(
                    learned or {},
                    facts.text,
                    profile,
                    first,
                    second,
                    (item[3], stronger[0][3]),
                    rng,
                )
                if compared and compared[0]["plan"] == second.id:
                    best, strategy = stronger[0], "predicted_escalation"
                elif compared and compared[0]["plan"] == first.id:
                    strategy = "first_model_only"
            elif not start_small:
                best = item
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
            **({"plans": compared} if compared else {}),
        },
    )


async def execute(
    graph: Graph,
    registry: dict[str, Component],
    ledger: Ledger,
    facts: Facts,
    cache: dict[Graph, Output],
    emit: Event,
    health: ProviderHealth | None = None,
    reserve_ms: float = 0.0,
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
        failure: str | None = None
        output = None
        provider_usage = ProviderUsage()
        recorded_usage = False
        is_model = component.family == "model"
        timeout = component.timeout
        try:
            ledger.reserve(component)
            available_ms = ledger.remaining_ms() - (reserve_ms if is_model else 0)
            timeout = min(component.timeout, max(1, available_ms) / 1000)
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
        except OSError:
            # The transport may notice the deadline just before this task does.
            expired = time.monotonic() - start >= 0.95 * timeout
            status = "timed_out" if expired else "failed"
            failure = None if expired else "connection"
        except (ArithmeticError, ValueError, KeyError, IndexError, TypeError) as exc:
            status = "failed"
            failure = (
                "budget"
                if str(exc) in BUDGET_ERRORS
                else "invalid_response"
                if is_model
                else "invalid_input"
            )
        finally:
            if not recorded_usage:
                ledger.charge(component, provider_usage.reserved_tokens)
            if status == "timed_out":
                # A provider that was answering, or was given less time than it
                # normally needs, is slow rather than broken.
                given_enough = (
                    timeout * 1000 >= component.latency_ms
                    if is_model
                    else timeout >= component.timeout
                )
                failure = (
                    "timeout"
                    if given_enough and not provider_usage.responded
                    else "deadline"
                )
            elapsed_ms = round((time.monotonic() - start) * 1000, 3)
            if health is not None and is_model:
                if status == "succeeded":
                    health.success(component.provider, elapsed_ms)
                elif failure in PROVIDER_FAILURES:
                    health.failure(component.provider, str(failure))
            emit(
                {
                    "event": "node",
                    "component": node.id,
                    "status": status,
                    "elapsed_ms": elapsed_ms,
                    **({"failure": failure} if failure else {}),
                    **({"truncated": True} if output and output.truncated else {}),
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


async def extra_call(
    component: Component,
    facts: Facts,
    deps: tuple[Output, ...],
    ledger: Ledger,
) -> tuple[Output | None, str]:
    """One model call outside the graph, charged to the same budget."""
    usage = ProviderUsage()
    recorded = False
    try:
        ledger.reserve(component)
        timeout = min(component.timeout, ledger.remaining_ms() / 1000)
        remaining = max(0, ledger.budget.tokens - ledger.tokens)
        output = await asyncio.wait_for(
            component.run(
                replace(facts, remaining_tokens=remaining, provider_usage=usage),
                deps,
                min(384, max(1, remaining // 3)),
                timeout,
            ),
            timeout,
        )
        if output.kind != "answer" or output.tokens < 0:
            raise ValueError("invalid_output_contract")
        ledger.charge(component, output.tokens)
        recorded = True
        return output, "succeeded"
    except asyncio.TimeoutError:
        return None, "timed_out"
    except (ArithmeticError, ValueError, OSError, KeyError, IndexError, TypeError):
        return None, "failed"
    finally:
        if not recorded:
            ledger.charge(component, usage.reserved_tokens)


async def self_check(
    component: Component,
    facts: Facts,
    first: Output,
    ledger: Ledger,
    emit: Event,
    sample: int = 1,
) -> tuple[float | None, Output | None]:
    """Get a second answer and score its agreement with the first.

    Word problems agree only when both reach the same number.
    """
    start = time.monotonic()
    emit({"event": "self_check", "component": component.id, "status": "running"})
    second, status = await extra_call(
        component, replace(facts, sample=sample), (), ledger
    )
    score = None
    if second is not None and facts.word_problem:
        if not second.truncated:
            second = replace(second, text=repair(second.text))
        value = None if second.truncated else final_number(second.text)
        score = float(value is not None and value == final_number(first.text))
    elif second is not None:
        score = agreement(first.text, second.text, facts.structured)
    emit(
        {
            "event": "self_check",
            "component": component.id,
            "status": status,
            "agreement": None if score is None else round(score, 4),
            "elapsed_ms": round((time.monotonic() - start) * 1000, 3),
        }
    )
    return score, second


# Logistic fits of correctness on token confidence for the small, medium and
# large tier, from 160 short factual questions (docs/adr/ADR-013). They only rank
# two answers to the same question and say nothing about other request types.
CORRECTNESS = ((0.20, 3.03), (-0.70, 7.28), (-1.05, 10.17))
TYPICAL_CONFIDENCE = 0.75
# Share of word problems solved when two solutions did or did not agree, from
# 100 GSM8K training problems with the 4B model.
AGREED_CORRECT = 0.95
DISAGREED_CORRECT = 0.88
# A later answer loses to an earlier one only when it looks this much worse.
KEEP_EARLIER_MARGIN = 0.25


def expected_correctness(quality: float, token_confidence: float | None) -> float:
    tier = sum(quality >= item[0] for item in MODEL_TIERS[1:])
    base, slope = CORRECTNESS[tier]
    value = TYPICAL_CONFIDENCE if token_confidence is None else token_confidence
    return 1 / (1 + math.exp(-(base + slope * (value - 0.7))))


def verify(
    output: Output,
    facts: Facts,
    grounding: tuple[Output, ...] | None = None,
    coverage: float | None = None,
) -> tuple[float | None, list[str]]:
    answer = output.text
    if not answer.strip():
        return 0, ["empty_answer"]
    if facts.structured:
        try:
            value = json.loads(output.text)
        except ValueError:
            return 0, ["invalid_json"]
        content = value.get("answer") if isinstance(value, dict) else None
        if content in (None, "", [], {}) or not str(content).strip():
            return 0, ["invalid_answer_schema"]
        if facts.required == ("evidence",) and not isinstance(content, str):
            return 0, ["invalid_answer_schema"]
        answer = str(content)
    if facts.sensitive:
        return 0, ["independent_verification_unavailable"]
    if facts.required == ("evidence",):
        # Only a line's leading label is a citation. Brackets inside a quoted
        # document belong to the document.
        cited = {
            match[1]
            for line in answer.splitlines()
            if (match := CITATION.match(line.strip()))
        }
        if not cited or not cited <= set(output.sources):
            return 0, ["invalid_citations"]
        if not set(CITATION.findall(facts.text)) <= cited:
            return 0, ["requested_source_missing"]
        if output.verification_issue:
            return 0, [output.verification_issue]
        if output.score < 0.23:
            return 0.45, ["weak_retrieval_match"]
        if coverage is not None and coverage < (
            MIN_COVERAGE_TWO_PARTS if " and " in facts.text.lower() else MIN_COVERAGE
        ):
            return round(coverage, 4), ["question_not_covered_by_evidence"]
        if grounding is not None and not quotes_match_sources(answer, grounding):
            return 0, ["citation_quote_mismatch"]
        if (clauses := requirements(facts.text)) and not relevant_answer(
            answer, clauses
        ):
            return 0, ["answer_relevance_insufficient"]
        if coverage is not None:
            question = re.sub(r"^\s*docs:\s*", "", facts.text, flags=re.IGNORECASE)
            quoted = [
                CITATION.sub("", line.strip(), count=1) for line in answer.splitlines()
            ]
            support = grade(question, key_terms(question), quoted, stem)
            if support == NONE:
                return 0, ["passage_lacks_the_requested_fact"]
            if support != FULL:
                return None, [RELATED_PASSAGE]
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
        learned: Weights | None = None,
    ) -> None:
        self.registry = registry
        self.learned = {} if learned is None else learned
        self.history = {} if history is None else history
        self.health = ProviderHealth()
        self.calibrations = (
            {calibration.task: calibration}
            if isinstance(calibration, Calibration)
            else calibration or {}
        )

    def fallback_ms(self, graph: Graph, options: list[Graph], ledger: Ledger) -> float:
        """Time to keep back so another model can still answer if this one hangs."""
        mine = [self.registry[node.id] for node in graph]
        if mine[-1].family != "model":
            return 0
        others = []
        for option in options:
            components = [self.registry[node.id] for node in option]
            if components[-1].provider != mine[-1].provider and ledger.fits(
                mine + components
            ):
                others.append(sum(item.latency_ms for item in components))
        if not others:
            return 0
        remaining = ledger.remaining_ms()
        return min(remaining / 2, max(1.25 * min(others), FALLBACK_SHARE * remaining))

    async def cross_check(
        self,
        terminal: Component,
        facts: Facts,
        first: Output,
        ledger: Ledger,
        emit: Event,
    ) -> float | None:
        """1 when a different model solves the word problem the same way, else 0.

        The result only sets how far to trust the answer. Sampling again and
        taking a majority doubled the cost for one more correct answer in 80.
        """
        others = sorted(
            (
                item
                for item in self.registry.values()
                if item.family == "model"
                and item.output == "answer"
                and not item.inputs
                and item.provider != terminal.provider
                and item.quality >= START_QUALITY
                and self.health.available(item.provider)
            ),
            key=lambda item: item.units,
        )
        if (
            not others
            or not ledger.fits(others[:1])
            or ledger.remaining_ms() < STEPS_TIME * others[0].latency_ms
        ):
            return None
        score, _ = await self_check(others[0], facts, first, ledger, emit, 0)
        return score

    async def passage_answers(
        self, facts: Facts, output: Output, ledger: Ledger, emit: Event
    ) -> bool | None:
        """Ask the largest model whether a related passage states the answer.

        None when no large model can be asked. Smaller ones say yes to anything.
        """
        judges = [
            item
            for item in self.registry.values()
            if item.family == "model"
            and item.output == "answer"
            and not item.inputs
            and item.quality >= JUDGE_QUALITY
            and self.health.available(item.provider)
        ]
        if not judges or not ledger.fits([judges[-1]]):
            return None
        judge, start = judges[-1], time.monotonic()
        passage = replace(output, kind="evidence", text=CITATION.sub("", output.text))
        reply, status = await extra_call(
            judge, replace(facts, passage_check=True), (passage,), ledger
        )
        verdict = None if reply is None else reply.text.strip().lower()[:3]
        answered = {"yes": True, "no": False, "no.": False}.get(verdict or "")
        emit(
            {
                "event": "passage_check",
                "component": judge.id,
                "status": status,
                "answered": answered,
                "elapsed_ms": round((time.monotonic() - start) * 1000, 3),
            }
        )
        return answered

    def time_limit(self, text: str, modality: str | None = None) -> int:
        """Default deadline when the caller sets none. Explicit limits always win.

        Tools and documents keep the short default. Open questions get room for
        one escalation and hard ones for a long answer from the largest model.
        """
        modality = modality or requested_modality(text)
        if modality != "text":
            return 25_000
        facts = analyze(text)
        if facts.required:
            return 8_000
        return 25_000 if facts.complexity >= 0.3 else 12_000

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
        learned = self.learned if use_history else {}
        # Exploring needs a random draw. Seeding it with the id keeps runs traceable.
        rng = random.Random(run_id) if use_history else None
        short = len(text.split()) <= SHORT_QUESTION
        first_model = ""
        exhausted: set[str] = set()
        retained: list[Candidate] = []
        # Fixed baselines ignore health so that comparisons stay reproducible.
        health = self.health if policy == "dynamic" else None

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
                "budget": asdict(budget),
                "policy": policy,
            }

        def conclude(reason: str) -> Outcome:
            """Stop. An earlier answer that was only unsure is still released."""
            nonlocal verification
            if not retained:
                return finish("abstained", reason)
            best = max(retained, key=lambda item: item.estimate)
            verification = {
                **best.verification,
                "status": "unverified",
                "next_action": "accept",
            }
            record({"event": "best_candidate", "reason": reason})
            record(verification)
            return finish("accepted", "best_earlier_answer_released", best.output)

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
        if profile == "auto":
            profile = (
                "speed"
                if facts.task in ("arithmetic", "lookup")
                else "balanced"
                if facts.task in ("general", "knowledge")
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
            and (profile == "speed" or short)
        )
        direct = (
            policy == "dynamic"
            and facts.task == "general"
            and not facts.required
            and not cascade
        )
        for attempt in range(count):
            close_attempt()
            start = time.monotonic()
            usable = options
            if health is not None:
                blocked = sorted(
                    {
                        self.registry[node.id].provider
                        for option in options
                        for node in option
                        if self.registry[node.id].family == "model"
                        and not health.available(self.registry[node.id].provider)
                    }
                )
                usable = [
                    option
                    for option in options
                    if not any(
                        self.registry[node.id].provider in blocked for node in option
                    )
                ]
                for provider in blocked:
                    record(
                        {
                            "event": "provider_skipped",
                            "component": provider,
                            "reason": "circuit_" + health.state(provider),
                        }
                    )
            selection = select(
                usable,
                self.registry,
                ledger,
                facts,
                profile,
                cache,
                history,
                cascade=cascade and attempt == 0,
                direct=direct and attempt == 0,
                health=health,
                learned=learned,
                rng=rng,
            )
            planner_ms += (time.monotonic() - start) * 1000
            if selection is None:
                return conclude(
                    "providers_unavailable"
                    if options and not usable
                    else "no_feasible_graph"
                    if options
                    else "no_matching_evidence"
                    if exhausted
                    else "no_eligible_graph",
                )
            graph, utility, rationale = selection
            options.remove(graph)
            first_model = graph[-1].id if attempt == 0 else first_model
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
            probes = [
                component.provider
                for component in (self.registry[node.id] for node in graph)
                if health is not None
                and component.family == "model"
                and health.claim(component.provider)
            ]
            try:
                output = await execute(
                    graph,
                    self.registry,
                    ledger,
                    facts,
                    cache,
                    record,
                    health,
                    self.fallback_ms(graph, usable, ledger)
                    if policy == "dynamic" and attempt + 1 < count
                    else 0,
                )
            finally:
                for provider in probes:
                    self.health.release(provider)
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
            solved = facts.word_problem and modality == "text"
            # The last step of a solution that was cut off is not wrong, only unfinished.
            if solved and not output.truncated:
                output = replace(output, text=repair(output.text))
            grounding = None
            if (
                facts.required == ("evidence",)
                and self.registry[graph[-1].id].family == "model"
            ):
                grounding = tuple(
                    cache[provenance[parent]] for parent in graph[-1].parents
                )
            evidence = cache.get(provenance[graph[0].id])
            confidence, checks = verify(
                output, facts, grounding, evidence.coverage if evidence else None
            )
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
            if (
                policy == "dynamic"
                and checks == [RELATED_PASSAGE]
                and profile != "speed"
            ):
                answered = await self.passage_answers(facts, output, ledger, record)
                if answered is False:
                    verification = {
                        "event": "verification",
                        "status": "failed",
                        "confidence": None,
                        "checks": ["passage_does_not_answer"],
                        "next_action": "abstain",
                        "sources": output.sources,
                    }
                    record(verification)
                    return finish("abstained", "passage_does_not_answer")
                if answered:
                    method = "model_passage_check"
            stronger = [
                option
                for option in options
                if self.registry[option[-1].id].family == "model"
                and self.registry[option[-1].id].quality > terminal.quality
            ]
            # Token probabilities and repeated samples say how sure a model is,
            # not whether it is right. They steer escalation and never count as
            # verification.
            open_answer = (
                policy == "dynamic"
                and confidence is None
                and checks == ["answer_correctness_unverified"]
                and terminal.family == "model"
                and not terminal.inputs
            )
            score = output.token_confidence if open_answer else None
            learns = cascade and short and score is not None
            unsure = False
            agreed = None
            if (
                open_answer
                and solved
                and profile == "quality"
                and not output.truncated
                and terminal.quality >= START_QUALITY
            ):
                # How sure a model sounds says little about a calculation. A
                # second solution that reaches the same number says a lot.
                agreed = await self.cross_check(terminal, facts, output, ledger, record)
            if agreed is not None:
                score, method = agreed, "solution_agreement"
                checks = ["solutions_agree" if agreed > 0.5 else "solutions_disagree"]
            elif score is not None:
                method = "token_confidence"
                record(
                    {
                        "event": "self_check",
                        "component": terminal.id,
                        "status": "succeeded",
                        "method": method,
                        "token_confidence": round(score, 4),
                    }
                )
            if learns:
                record(
                    {
                        "event": "model_tokens",
                        "arm": arm(terminal, "tokens"),
                        "tokens": output.tokens,
                    }
                )
            if (
                learns
                and score is not None
                and stronger
                and attempt == 0
                and rationale["strategy"] in ("cascade", "first_model_only")
            ):
                record(
                    {
                        "event": "first_try",
                        "arm": arm(terminal, profile),
                        "signals": signals(text),
                        "kept": score >= ESCALATE_BELOW[profile],
                    }
                )
            if (
                open_answer
                and agreed is None
                and attempt + 1 < count
                and stronger
                and rationale["strategy"] != "first_model_only"
            ):
                cheapest = [
                    self.registry[node.id]
                    for node in min(
                        stronger,
                        key=lambda g: sum(self.registry[n.id].units for n in g),
                    )
                ]
                wait = sum(item.latency_ms for item in cheapest)
                can_escalate = ledger.fits(cheapest) and wait <= ledger.remaining_ms()
                if (
                    score is None
                    and can_escalate
                    and ledger.fits([terminal, *cheapest])
                ):
                    # No token probabilities: compare two samples instead.
                    score, _ = await self_check(terminal, facts, output, ledger, record)
                    method = None if score is None else "self_consistency"
                    can_escalate = wait <= ledger.remaining_ms()
                unsure = (
                    score is not None
                    and can_escalate
                    and score
                    < (
                        ESCALATE_BELOW[profile]
                        if method == "token_confidence"
                        else PROFILES[profile][2]
                    )
                )
            if unsure:
                checks = [f"{method}_low"]
                options = stronger
            elif agreed is None and score is not None and score < RELEASE_FLOOR:
                confidence, checks = score, ["confidence_below_release_floor"]
            if output.truncated:
                checks = [*checks, "answer_truncated"]
            accepted = not unsure and (
                confidence is None or confidence >= PROFILES[profile][2]
            )
            shown = score if score is not None else confidence
            verification = {
                "event": "verification",
                "status": "inconclusive"
                if unsure
                else "failed"
                if not accepted
                else "unverified"
                if confidence is None
                else "passed",
                "confidence": round(shown, 4) if shown is not None else None,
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
            if open_answer and (
                agreed is not None or score is None or score >= RELEASE_FLOOR
            ):
                estimate = (
                    expected_correctness(
                        terminal.quality,
                        score if method == "token_confidence" else None,
                    )
                    if agreed is None
                    else AGREED_CORRECT
                    if agreed > 0.5
                    else DISAGREED_CORRECT
                )
                verification["expected_correctness"] = round(estimate, 4)
                if learns and score is not None:
                    # How sure a model sounds is one signal. Whether a second
                    # model gave the same answer is another.
                    overlap = None
                    if retained:
                        overlap = same_answer(
                            text, retained[0].output.text, output.text
                        )
                        record(
                            {
                                "event": "second_opinion",
                                "arm": arm(self.registry[first_model], "same"),
                                "signals": signals(text),
                                "agreement": round(overlap, 4),
                            }
                        )
                    name = arm(terminal, "alone" if overlap is None else "checked")
                    clues = answer_signals(score, overlap)
                    chance = predict(learned, name, clues)
                    if chance is not None:
                        verification["calibrated_probability"] = round(chance, 4)
                        record(
                            {
                                "event": "answer_estimate",
                                "arm": name,
                                "signals": clues,
                                "probability": round(chance, 4),
                            }
                        )
                retained.append(Candidate(output, verification, estimate))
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
            if accepted and any(
                item.estimate > retained[-1].estimate + KEEP_EARLIER_MARGIN
                for item in retained[:-1]
            ):
                # A larger model does not automatically overrule a surer answer.
                return conclude("stronger_model_less_sure")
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
        return conclude(reason)
