"""Reproducible comparison of fixed, static and dynamic routing policies."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import platform
import random
import re
import statistics
import tempfile
import time
from pathlib import Path, PureWindowsPath
from typing import NamedTuple, cast

from neuroroute.components import Corpus, analyze, registry
from neuroroute.engine import Budget, Engine, Outcome
from neuroroute.llama import installed_llama_models, llama
from neuroroute.storage import Store


class Case(NamedTuple):
    text: str
    expected: str
    mode: str


def held_out() -> list[Case]:
    rng = random.Random(9462)
    examples = []
    for index in range(48):
        left, right = rng.randint(12, 89), rng.randint(2, 9)
        operation = ("+", "-", "*")[index % 3]
        result = {"+": left + right, "-": left - right, "*": left * right}[operation]
        examples.append(
            Case(f"Calculate: {left} {operation} {right}", str(result), "numeric")
        )
    groups = [
        (
            "Relay",
            (
                "which tier handles interactive requests",
                "interactive requests tier",
                "name the interactive tier",
                "who handles interactive requests",
                "identify the interactive route",
                "tier handles interactive workloads",
            ),
        ),
        (
            "30 days",
            (
                "execution metadata retention",
                "how long is metadata retained",
                "execution metadata retained",
                "duration of retention",
                "retention period for execution metadata",
                "demo policy on retained metadata",
            ),
        ),
        (
            "Atlas",
            (
                "batch compute tier",
                "which tier serves batch compute",
                "name the batch tier",
                "batch compute routing",
                "batch compute capacity",
                "identify the batch compute tier",
            ),
        ),
    ]
    for expected, prompts in groups:
        examples.extend(Case("Docs: " + prompt, expected, "term") for prompt in prompts)
    for key, value in (("relay", 18), ("vector", 35), ("atlas", 62)):
        examples.extend(
            Case("Lookup:" + whitespace + key, f"{value} ms", "term")
            for whitespace in (" ", "  ", "\t", " \t ")
        )
    examples.extend(
        Case(text, expected, "term")
        for text, expected in [
            ("What is the capital of France?", "Paris"),
            ("What is the capital of Italy?", "Rome"),
            ("How many days are in a week?", "seven|7"),
            ("Name the largest planet.", "Jupiter"),
            ("Which ocean is the largest?", "Pacific"),
            ("What gas do plants release in photosynthesis?", "oxygen"),
        ]
    )
    examples.extend(
        Case(f"Return JSON containing the answer to {prompt}", expected, "json")
        for prompt, expected in [
            ("the capital city of Japan", "Tokyo"),
            ("the opposite of cold", "hot"),
            ("the color of a ripe banana", "yellow"),
            ("the planet with rings", "Saturn"),
            ("the capital city of Spain", "Madrid"),
            ("the natural satellite of Earth", "Moon"),
        ]
    )
    examples.extend(
        Case("Docs: " + term, "", "abstain")
        for term in (
            "unicorns",
            "tides",
            "sandwiches",
            "comets",
            "hexagons",
            "waterfalls",
            "balloons",
            "violets",
            "songbirds",
            "snowstorms",
            "sapphires",
            "monsoons",
        )
    )
    rng.shuffle(examples)
    return examples


def correct(case: Case, result: Outcome) -> bool:
    if case.mode == "abstain":
        return result["status"] == "abstained"
    if result["status"] != "accepted":
        return False
    text = str(result["answer"]).strip()
    if case.mode == "numeric":
        matches = re.findall(r"(?<!\w)-?\d+(?:\.\d+)?", text)
        return len(matches) == 1 and float(matches[0]) == float(case.expected)
    if case.mode == "json":
        try:
            obj = json.loads(text)
        except ValueError:
            return False
        if not isinstance(obj, dict):
            return False
        text = str(obj.get("answer", ""))
    return any(
        re.search(r"\b" + re.escape(word) + r"\b", text, re.IGNORECASE)
        for word in case.expected.split("|")
    )


async def evaluate(
    ports: tuple[int, ...], policies: tuple[str, ...], limit: int | None = None
) -> dict:
    available = installed_llama_models(ports)
    if ports and len(available) != len(ports):
        raise RuntimeError(
            f"Requested {len(ports)} model servers, found {len(available)}"
        )
    if ("light" in policies or "strong" in policies) and len(available) < 2:
        raise RuntimeError(
            "Fixed baselines require at least two local models in ascending tiers"
        )
    engine = Engine(
        registry(
            Corpus(),
            providers=tuple(llama(*model, output_cap=24) for model in available),
            provider_names=tuple(name for _, name in available),
        )
    )
    budget = Budget(timeout_ms=24000 if ports else 8000, tokens=300)
    for port, model in available:
        await llama(port, model)(analyze("What is one plus one?"), (), 16, 15)
    cases = held_out()
    if limit is not None:
        by_mode: dict[tuple[str, str], list[Case]] = {}
        for case in cases:
            task = analyze(case.text).task
            by_mode.setdefault((case.mode, task), []).append(case)
        cases = [
            group[position]
            for position in range(max(map(len, by_mode.values())))
            for group in by_mode.values()
            if position < len(group)
        ][:limit]
    report = {}
    for policy in policies:
        history = {}
        if policy == "dynamic-warmed":
            with tempfile.TemporaryDirectory() as scratch:
                store = Store(Path(scratch) / "history.sqlite")
                engine.history = history
                for text in (
                    "9+1",
                    "10+9",
                    "lookup: relay",
                    "docs: interactive requests",
                    "What is a whale?",
                    "Give me JSON for the capital of the United States",
                ):
                    store.save(await engine.infer(text, budget=budget), history)
        engine.history = history
        rows = []
        for case in cases:
            result = await engine.infer(
                case.text,
                budget=budget,
                policy="dynamic" if policy == "dynamic-warmed" else policy,
            )
            rows.append((case, result))
        successes = [correct(case, result) for case, result in rows]
        usages = [cast(dict[str, float], result["usage"]) for _, result in rows]
        latencies = sorted(usage["elapsed_ms"] for usage in usages)
        passing = sum(successes)
        report[policy] = {
            "n": len(rows),
            "success": passing,
            "success_rate": round(passing / len(rows), 4),
            "mean_ms": round(statistics.mean(latencies), 2),
            "p50_ms": round(statistics.median(latencies), 2),
            "p95_ms": round(latencies[math.ceil(0.95 * len(rows)) - 1], 2),
            "mean_tokens": round(statistics.mean(item["tokens"] for item in usages), 2),
            "mean_units": round(statistics.mean(item["units"] for item in usages), 2),
            "mean_cost_usd": round(
                statistics.mean(item["estimated_api_cost_usd"] for item in usages), 8
            ),
            "total_cost_usd": round(
                sum(item["estimated_api_cost_usd"] for item in usages), 8
            ),
            "mean_nodes": round(
                statistics.mean(
                    sum(len(graph["nodes"]) for graph in cast(list, result["graphs"]))
                    for _, result in rows
                ),
                2,
            ),
            "model_calls": sum(int(item["models"]) for item in usages),
            "mean_planning_ms": round(
                statistics.mean(
                    float(str(result["planning_ms"])) for _, result in rows
                ),
                3,
            ),
            "replans": sum(len(cast(list, result["graphs"])) > 1 for _, result in rows),
            "verified": sum(
                cast(dict, result["verification"]).get("status") == "passed"
                for _, result in rows
            ),
            "abstentions": sum(result["status"] == "abstained" for _, result in rows),
            "accepted_over_budget": sum(
                result["status"] == "accepted"
                and (
                    usage["units"] > budget.units
                    or usage["models"] > budget.models
                    or usage["tools"] > budget.tools
                    or usage["tokens"] > budget.tokens
                )
                for (_, result), usage in zip(rows, usages, strict=True)
            ),
            "success_by_task": {
                task: sum(
                    success
                    for ((_, item), success) in zip(rows, successes, strict=True)
                    if item["task"] == task
                )
                for task in sorted({str(item["task"]) for _, item in rows})
            },
        }
        print(policy, report[policy], flush=True)
    return {
        "label": f"Measured on {len(cases)} reference cases per policy"
        + (" with local CPU models." if ports else " with deterministic components."),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "models": [PureWindowsPath(model).name for _, model in available],
        "wall_clock_unix": time.time(),
        "policies": report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", type=int, nargs="*", default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--routing-only", action="store_true")
    parser.add_argument("--cases", type=int)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.cases is not None and args.cases < 1:
        parser.error("--cases must be positive")
    if not 1 <= args.repeats <= 20:
        parser.error("--repeats must be between 1 and 20")
    dynamic = (
        "full",
        "static",
        "dynamic-unverified",
        "dynamic-verified",
        "dynamic",
        "dynamic-warmed",
    )
    policies = dynamic if args.routing_only else ("light", "strong", *dynamic)

    async def repeat() -> dict:
        cycles = [
            await evaluate(
                tuple(args.ports),
                policies if index % 2 == 0 else tuple(reversed(policies)),
                args.cases,
            )
            for index in range(args.repeats)
        ]
        if len(cycles) == 1:
            return cycles[0]
        return {
            "repeats": len(cycles),
            "by_policy": {
                name: {
                    metric: [cycle["policies"][name][metric] for cycle in cycles]
                    for metric in (
                        "success_rate",
                        "mean_ms",
                        "p50_ms",
                        "p95_ms",
                        "mean_tokens",
                    )
                }
                for name in policies
            },
            "runs": cycles,
        }

    report = asyncio.run(repeat())
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
