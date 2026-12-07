"""Latency, model calls and cost for each route dynamic routing chose.

Runs every natural-language request through the dynamic policy with both
local models and groups the executions by the path that answered them, so
the measured tiers can be compared with the problem statement's example of
an easy, a moderate and a high-risk request.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
from pathlib import Path
from typing import cast

from benchmarks.natural import load, scored
from neuroroute.components import Corpus, analyze, registry
from neuroroute.engine import Budget, Engine, Outcome
from neuroroute.llama import installed_llama_models, llama

TIERS = (
    ("tool", "Tool only: calculator or catalog"),
    ("first", "First model alone, sure enough to stop"),
    ("retrieval", "Retrieval and cited extract"),
    ("large", "Largest model directly (complex request)"),
    ("escalated", "First model unsure, escalated to a larger model"),
    ("abstain", "Advice request: abstains before any model runs"),
)


def tier(result: Outcome) -> str:
    graphs = cast(list[dict[str, list[dict[str, str]]]], result["graphs"])
    nodes = [node["id"] for graph in graphs for node in graph["nodes"]]
    models = [node for node in nodes if node.startswith("model-")]
    if not graphs:
        return "abstain"
    if "retrieve" in nodes:
        return "retrieval"
    if not models:
        return "tool"
    if len(graphs) > 1:
        return "escalated"
    return "large" if float(str(result["complexity"])) >= 0.3 else "first"


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


async def evaluate(ports: tuple[int, ...]) -> dict[str, object]:
    available = installed_llama_models(ports)
    if len(available) < 2:
        raise RuntimeError("Start at least two local model servers first")
    engine = Engine(
        registry(
            Corpus(),
            providers=tuple(llama(*m, output_cap=128) for m in available),
            provider_names=tuple(name for _, name in available),
        )
    )
    budget = Budget(timeout_ms=24000, tokens=1500)
    for port, model in available:
        await llama(port, model)(analyze("What is one plus one?"), (), 16, 15)
    rows = []
    for index, case in enumerate(load()):
        result = await engine.infer(
            str(case["text"]), budget=budget, policy="dynamic", use_history=False
        )
        usage = cast(dict[str, float], result["usage"])
        rows.append(
            {
                "case": index,
                "tier": tier(result),
                "status": result["status"],
                "correct": scored(case, result),
                "elapsed_ms": usage["elapsed_ms"],
                "models": usage["models"],
                "cost_usd": usage["estimated_api_cost_usd"],
            }
        )
    summary = {}
    for key, label in TIERS:
        subset = [row for row in rows if row["tier"] == key]
        if not subset:
            continue
        latency = [float(cast(float, row["elapsed_ms"])) for row in subset]
        graded = [row["correct"] for row in subset if row["correct"] is not None]
        summary[key] = {
            "label": label,
            "requests": len(subset),
            "median_ms": round(statistics.median(latency), 1),
            "p95_ms": round(percentile(latency, 0.95), 1),
            "mean_model_calls": round(
                statistics.mean(float(cast(float, r["models"])) for r in subset), 2
            ),
            "mean_cost_usd": round(
                statistics.mean(float(cast(float, r["cost_usd"])) for r in subset), 8
            ),
            "scored_correct": f"{sum(bool(ok) for ok in graded)}/{len(graded)}",
        }
        print(key, json.dumps(summary[key]), flush=True)
    return {
        "label": "Dynamic policy on 255 natural-language requests, local CPU models, "
        "128-token answers.",
        "models": [Path(model.replace("\\", "/")).name for _, model in available],
        "tiers": summary,
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", type=int, nargs="+", default=[11435, 11436])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(evaluate(tuple(args.ports)))
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
