"""Exercise the real planner against reproducible, injected component failures."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from dataclasses import replace
from pathlib import Path
from time import perf_counter

from neuroroute.components import Corpus, Facts, Output, registry
from neuroroute.engine import Engine, Outcome

FIXTURES = (
    ("weak_retrieval", "orchid", "Orchid inventory closes every Thursday."),
    ("contradictory_draft", "beacon", "Beacon checks run every Monday."),
    ("provider_failure", "cedar", "Cedar deliveries arrive before noon."),
    ("unrecoverable", "quartz", "Quartz calibration uses two samples."),
    ("clean", "maple", "Maple inspections take three hours."),
)
POLICIES = ("static", "dynamic-verified", "dynamic")


async def run_case(failure: str, topic: str, source: str, policy: str) -> Outcome:
    components = registry(Corpus({topic: source}))
    extract = components["extract-evidence"]
    retrieve = components["retrieve"]

    async def primary_retrieval(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        evidence = await retrieve.run(facts, deps, tokens, timeout)
        return replace(evidence, score=0.1) if failure == "weak_retrieval" else evidence

    async def primary_answer(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        if failure == "provider_failure":
            raise OSError("simulated_provider_failure")
        output = await extract.run(facts, deps, tokens, timeout)
        if failure in ("contradictory_draft", "unrecoverable"):
            return replace(output, text=f"[{topic}#1] No such procedure exists.")
        return output

    components["retrieve"] = replace(retrieve, run=primary_retrieval)
    if failure in ("contradictory_draft", "provider_failure", "unrecoverable"):
        components["extract-evidence"] = replace(extract, quality=0.75)
        components["primary-model"] = replace(
            extract,
            id="primary-model",
            quality=1,
            units=2,
            family="model",
            run=primary_answer,
        )
    if failure == "unrecoverable":
        components.pop("extract-evidence")
    return await Engine(components).infer(
        f"Docs: {topic}", profile="quality", policy=policy
    )


async def benchmark(repeats: int) -> dict:
    rows = []
    for round_id in range(1, repeats + 1):
        order = POLICIES if round_id % 2 else tuple(reversed(POLICIES))
        for failure, topic, source in FIXTURES:
            for policy in order:
                start = perf_counter()
                outcome = await run_case(failure, topic, source, policy)
                elapsed_ms = (perf_counter() - start) * 1000
                correct = (
                    outcome["status"] == "abstained"
                    if failure == "unrecoverable"
                    else outcome.get("answer") == f"[{topic}#1] {source}"
                    and outcome["status"] == "accepted"
                )
                rows.append(
                    {
                        "round": round_id,
                        "case": failure,
                        "policy": policy,
                        "correct": correct,
                        "status": outcome["status"],
                        "reason": outcome["reason"],
                        "elapsed_ms": round(elapsed_ms, 3),
                        "usage": outcome["usage"],
                        "graphs": outcome["graphs"],
                        "failed_nodes": [
                            event["component"]
                            for event in outcome["trace"]
                            if event["event"] == "node" and event["status"] == "failed"
                        ],
                        "verification_events": [
                            event
                            for event in outcome["trace"]
                            if event["event"] == "verification"
                        ],
                    }
                )
    by_policy = {}
    for policy in POLICIES:
        runs = [row for row in rows if row["policy"] == policy]
        timings = sorted(row["elapsed_ms"] for row in runs)
        by_policy[policy] = {
            "correct": sum(row["correct"] for row in runs),
            "requests": len(runs),
            "p95_ms": timings[math.ceil(len(timings) * 0.95) - 1],
            "model_calls": sum(row["usage"]["models"] for row in runs),
            "revisions": sum(max(0, len(row["graphs"]) - 1) for row in runs),
        }
    return {
        "repeats": repeats,
        "cases": len(FIXTURES),
        "by_policy": by_policy,
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    report = asyncio.run(benchmark(args.repeats))
    for policy, summary in report["by_policy"].items():
        print(
            f"{policy}: {summary['correct']}/{summary['requests']} correct, "
            f"{summary['model_calls']} model calls, p95 {summary['p95_ms']:.3f} ms"
        )
    for row in report["rows"]:
        if row["round"] != 1 or row["policy"] != "dynamic":
            continue
        graphs = [
            " + ".join(node["id"] for node in graph["nodes"]) for graph in row["graphs"]
        ]
        checks = [
            check for event in row["verification_events"] for check in event["checks"]
        ]
        print(f"{row['case']}: {' -> '.join(graphs)} | {checks} | {row['status']}")
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
