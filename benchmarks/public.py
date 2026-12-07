"""Evaluate routing policies on public benchmark questions with local models.

Fetches the first 50 GSM8K test problems and 50 MMLU high-school geography
test questions from the Hugging Face datasets-server API and caches them in
benchmarks/.public-cache (git-ignored). The saved report holds row indices,
routes and scores only, never question text.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import statistics
from pathlib import Path
from typing import cast

import httpx

from benchmarks.charts import Point, scatter
from neuroroute.components import Corpus, analyze, registry
from neuroroute.engine import Budget, Engine, Outcome
from neuroroute.llama import installed_llama_models, llama

CACHE = Path(__file__).with_name(".public-cache")
ROWS = "https://datasets-server.huggingface.co/rows"
SOURCES = {
    "gsm8k": {"dataset": "openai/gsm8k", "config": "main"},
    "mmlu-geography": {"dataset": "cais/mmlu", "config": "high_school_geography"},
}
POLICIES = ("light", "strong", "full", "dynamic")
NAMES = {
    "light": "always small",
    "strong": "always largest",
    "full": "full pipeline",
    "dynamic": "dynamic",
}


def chart(report: dict[str, object]) -> str:
    points = []
    for policy, summary in cast(dict[str, dict[str, dict[str, float]]], report).items():
        n = sum(item["n"] for item in summary.values())
        right = sum(item["correct"] for item in summary.values())
        cost = sum(item["total_cost_usd"] for item in summary.values()) / n
        points.append(
            Point(
                NAMES[policy],
                "dynamic" if policy == "dynamic" else "fixed",
                round(cost, 8),
                right / n,
                f"{right}/{n} correct, ${cost:.8f} per question",
            )
        )
    return scatter(
        points,
        title="GSM8K and MMLU questions: accuracy against cost",
        x_label="Mean estimated cost per question (USD)",
        cost_axis=True,
    )


LIMIT = 50


def fetch(name: str) -> list[dict[str, object]]:
    path = CACHE / f"{name}.json"
    if not path.exists():
        params = {**SOURCES[name], "split": "test", "offset": 0, "length": LIMIT}
        response = httpx.get(ROWS, params=params, timeout=30)
        response.raise_for_status()
        CACHE.mkdir(exist_ok=True)
        path.write_text(response.text, encoding="utf-8")
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [item["row"] for item in payload["rows"]]


def cases() -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for index, row in enumerate(fetch("gsm8k")):
        expected = str(row["answer"]).rsplit("####", 1)[1].strip().replace(",", "")
        items.append(
            {
                "dataset": "gsm8k",
                "index": index,
                "text": row["question"],
                "expected": expected,
            }
        )
    for index, row in enumerate(fetch("mmlu-geography")):
        choices = "\n".join(
            f"{letter}) {choice}"
            for letter, choice in zip("ABCD", cast(list, row["choices"]), strict=True)
        )
        text = f"{row['question']}\n{choices}\nAnswer with the letter only."
        items.append(
            {
                "dataset": "mmlu-geography",
                "index": index,
                "text": text,
                "expected": "ABCD"[int(cast(int, row["answer"]))],
            }
        )
    return items


def correct(case: dict[str, object], result: Outcome) -> bool:
    if result["status"] != "accepted" or not result["answer"]:
        return False
    answer = str(result["answer"])
    if case["dataset"] == "gsm8k":
        numbers = re.findall(r"-?\d+(?:\.\d+)?", answer.replace(",", ""))
        return bool(numbers) and float(numbers[-1]) == float(str(case["expected"]))
    letter = re.search(r"\b([ABCD])\b", answer)
    return letter is not None and letter[1] == case["expected"]


async def evaluate(ports: tuple[int, ...]) -> dict[str, object]:
    available = installed_llama_models(ports)
    if len(available) < 2:
        raise RuntimeError("Start at least two local model servers first")
    engine = Engine(
        registry(
            Corpus(),
            providers=tuple(llama(*model, output_cap=128) for model in available),
            provider_names=tuple(name for _, name in available),
        )
    )
    budget = Budget(timeout_ms=90000, tokens=1500)
    items = cases()
    report: dict[str, object] = {}
    rows: dict[str, list[dict[str, object]]] = {policy: [] for policy in POLICIES}
    for policy in POLICIES:
        for case in items:
            result = await engine.infer(
                str(case["text"]), budget=budget, policy=policy, use_history=False
            )
            usage = cast(dict[str, float], result["usage"])
            rows[policy].append(
                {
                    "dataset": case["dataset"],
                    "index": case["index"],
                    "task": result["task"],
                    "status": result["status"],
                    "correct": correct(case, result),
                    "models": usage["models"],
                    "tokens": usage["tokens"],
                    "cost_usd": usage["estimated_api_cost_usd"],
                    "elapsed_ms": usage["elapsed_ms"],
                    "graphs": [
                        graph["nodes"][-1]["id"]
                        for graph in cast(list, result["graphs"])
                    ],
                    "self_check": [
                        event.get("agreement")
                        for event in cast(list, result["trace"])
                        if event["event"] == "self_check" and "agreement" in event
                    ],
                }
            )
        summary = {}
        for dataset in SOURCES:
            subset = [row for row in rows[policy] if row["dataset"] == dataset]
            latencies = sorted(float(cast(float, row["elapsed_ms"])) for row in subset)
            summary[dataset] = {
                "n": len(subset),
                "correct": sum(bool(row["correct"]) for row in subset),
                "model_calls": sum(int(cast(int, row["models"])) for row in subset),
                "total_cost_usd": round(
                    sum(float(cast(float, row["cost_usd"])) for row in subset), 8
                ),
                "mean_ms": round(statistics.mean(latencies), 1),
                "p95_ms": round(latencies[math.ceil(0.95 * len(latencies)) - 1], 1),
                "escalations": sum(
                    len(cast(list, row["graphs"])) > 1 for row in subset
                ),
                "routed_tasks": dict(
                    sorted(
                        {
                            str(task): sum(row["task"] == task for row in subset)
                            for task in {row["task"] for row in subset}
                        }.items()
                    )
                ),
            }
        report[policy] = summary
        print(policy, json.dumps(summary), flush=True)
    return {
        "label": f"First {LIMIT} test rows of each dataset, local CPU models.",
        "sources": SOURCES,
        "models": [Path(model.replace("\\", "/")).name for _, model in available],
        "policies": report,
        "rows": rows,
        "analyzer_tasks": {
            dataset: sorted(
                {
                    analyze(str(case["text"])).task
                    for case in items
                    if case["dataset"] == dataset
                }
            )
            for dataset in SOURCES
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", type=int, nargs="+", default=[11435, 11436])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chart", type=Path)
    parser.add_argument(
        "--from-report", action="store_true", help="Redraw the chart from --output"
    )
    args = parser.parse_args()
    if args.from_report:
        report = json.loads(args.output.read_text(encoding="utf-8"))
    else:
        report = asyncio.run(evaluate(tuple(args.ports)))
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.chart:
        args.chart.write_text(chart(report["policies"]), encoding="utf-8")


if __name__ == "__main__":
    main()
