"""Train operational routing history on one split and freeze it for paired tests."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from neuroroute.components import Corpus, Facts, Output, Runner, registry
from neuroroute.engine import Budget, Engine
from neuroroute.llama import installed_llama_models, llama
from neuroroute.storage import Store

TRAIN = (
    "What color is fresh grass?",
    "Which planet is closest to the Sun?",
    "What is the opposite of cold?",
    "What sound does a dog make?",
    "Name the star that Earth orbits.",
    "Which animal gives us wool?",
    "What is the freezing point of water in Celsius?",
    "Which day follows Monday?",
)
TEST = (
    ("rain", "What falls from clouds during a rainstorm?", "rain"),
    ("spider", "How many legs does a spider have?", r"eight|8"),
    ("moon", "What is the name of Earth's natural satellite?", "moon"),
    ("winter", "Which season comes after autumn?", "winter"),
    ("ocean", "Which ocean is the largest?", "Pacific"),
    ("math", "Calculate: 17 * 3", "51"),
    ("lookup", "Lookup: vector", "35 ms"),
)
BUDGET = Budget(timeout_ms=8000, models=2, tokens=384)
FAILURE_DELAY_MS = 150


async def evaluate(
    providers: tuple[Runner, Runner], *, degraded: bool, repeats: int
) -> dict:
    async def preferred(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        if degraded:
            await asyncio.sleep(FAILURE_DELAY_MS / 1000)
            raise OSError("injected_primary_provider_fault")
        return await providers[1](facts, deps, tokens, timeout)

    components = registry(Corpus(), providers=(providers[0], preferred))
    engine = Engine(components)
    with TemporaryDirectory() as temp:
        store = Store(Path(temp) / "training.sqlite")
        for question in TRAIN:
            outcome = await engine.infer(question, "quality", BUDGET)
            store.save(outcome, engine.history)
        # Freeze the persisted observations. Neither test arm writes to the store.
        history = store.history()
    engine = Engine(components, history)
    rows = []
    for round_id in range(1, repeats + 1):
        for index, (case, question, expected) in enumerate(TEST):
            modes = (False, True) if (index + round_id) % 2 else (True, False)
            for learned in modes:
                start = perf_counter()
                run = await engine.infer(
                    question, "quality", BUDGET, use_history=learned
                )
                elapsed_ms = (perf_counter() - start) * 1000
                answer = run["answer"]
                correct = (
                    run["status"] == "accepted"
                    and isinstance(answer, str)
                    and bool(re.search(rf"\b(?:{expected})\b", answer, re.IGNORECASE))
                )
                rows.append(
                    {
                        "round": round_id,
                        "case": case,
                        "mode": "learned" if learned else "cold",
                        "correct": correct,
                        "elapsed_ms": round(elapsed_ms, 3),
                        "model_calls": run["usage"]["models"],
                        "answer": answer,
                        "graphs": run["graphs"],
                    }
                )
    summary = {}
    for mode in ("cold", "learned"):
        selected = [row for row in rows if row["mode"] == mode]
        times = sorted(row["elapsed_ms"] for row in selected)
        summary[mode] = {
            "correct": sum(row["correct"] for row in selected),
            "trials": len(selected),
            "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
            "model_calls": sum(row["model_calls"] for row in selected),
        }
    return {
        "injected_failure_ms": FAILURE_DELAY_MS if degraded else None,
        "observed_history": [
            {
                "task": task,
                "component": component,
                "latency_ms": latency,
                "reliability": reliability,
            }
            for (task, component), (latency, reliability) in sorted(history.items())
        ],
        "summary": summary,
        "rows": rows,
    }


async def run(providers: tuple[Runner, Runner], repeats: int) -> dict:
    return {
        "clean": await evaluate(providers, degraded=False, repeats=repeats),
        "degraded": await evaluate(providers, degraded=True, repeats=repeats),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", nargs=2, type=int, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1 or any(not 1024 <= port <= 65535 for port in args.ports):
        parser.error("use positive repeats and valid loopback ports")
    models = installed_llama_models(tuple(args.ports))
    if len(models) != 2 or len({name for _, name in models}) != 2:
        parser.error("start two distinct local llama.cpp providers")
    first, second = models
    report = asyncio.run(
        run((llama(*first, output_cap=24), llama(*second, output_cap=24)), args.repeats)
    )
    artifact = {
        "training_prompts": TRAIN,
        "test_cases": TEST,
        "repeats": args.repeats,
        "models": [Path(name).name for _, name in models],
        **report,
    }
    if args.output:
        args.output.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps({name: data["summary"] for name, data in report.items()}, indent=2)
    )


if __name__ == "__main__":
    main()
