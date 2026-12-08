"""Compare routing with fixed pipelines on public data that was never used for tuning.

python -m benchmarks.unseen OUT.json POLICY... with the 0.5B model on port 11436
and the 4B model on port 11440. Policies: strong, dynamic, learning.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

from neuroroute.components import Corpus, registry
from neuroroute.engine import Budget, Engine
from neuroroute.llama import llama

ROWS = "https://datasets-server.huggingface.co/rows"
BUDGET = Budget(timeout_ms=90_000, tokens=2048)


def rows(dataset: str, config: str, split: str, offset: int, count: int) -> list[dict]:
    found: list[dict] = []
    while len(found) < count:
        query: dict[str, str | int] = {
            "dataset": dataset,
            "config": config,
            "split": split,
            "offset": offset + len(found),
            "length": min(100, count - len(found)),
        }
        for attempt in range(8):
            try:
                response = httpx.get(ROWS, params=query, timeout=60)
                response.raise_for_status()
                break
            except httpx.HTTPError:
                if attempt == 7:
                    raise
                time.sleep(15)
        found += [item["row"] for item in response.json()["rows"]]
    return found


def cases() -> list[dict]:
    result = []

    def add(kind: str, question: str, answers: list[str]) -> None:
        result.append({"kind": kind, "q": question, "a": answers})

    for row in rows("akariasai/PopQA", "default", "test", 5000, 100):
        add("popqa", row["question"], json.loads(row["possible_answers"]))
    for row in rows("mandarjoshi/trivia_qa", "rc.nocontext", "validation", 0, 100):
        answer = row["answer"]
        add("triviaqa", row["question"], [answer["value"], *answer["aliases"]])
    for row in rows(
        "google-research-datasets/nq_open", "nq_open", "validation", 0, 100
    ):
        add("nq", row["question"], row["answer"])
    for row in rows("allenai/sciq", "default", "test", 600, 80):
        add("sciq", row["question"], [row["correct_answer"]])
    for row in rows("openai/gsm8k", "main", "test", 1000, 40):
        add("gsm8k", row["question"], [row["answer"].rsplit("####", 1)[1].strip()])
    for subject in ("global_facts", "high_school_geography"):
        for row in rows("cais/mmlu", subject, "test", 0, 30):
            options = "\n".join(
                f"{letter}) {choice}"
                for letter, choice in zip("ABCD", row["choices"], strict=True)
            )
            question = f"{row['question']}\n{options}\nAnswer with the letter only."
            add("mmlu", question, ["ABCD"[row["answer"]]])
    return result


def words(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9]+", text.lower())) + " "


def correct(case: dict, text: str | None) -> bool:
    """One rule for every policy. Short answers match any accepted whole phrase."""
    text = text or ""
    if case["kind"] == "gsm8k":
        text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
        number = r"-?\d+(?:\.\d+)?"
        found = re.findall(
            rf"answer\s*(?:is)?\s*:?\D{{0,12}}?({number})", text, re.IGNORECASE
        ) or re.findall(number, text)
        return bool(found) and float(found[-1]) == float(case["a"][0].replace(",", ""))
    if case["kind"] == "mmlu":
        letter = re.search(r"\b([ABCD])\b", text)
        return bool(letter) and letter[1] == case["a"][0]
    return any(words(item).strip() and words(item) in words(text) for item in case["a"])


class GpuMeter:
    """Samples nvidia-smi twice a second while a policy runs."""

    def __enter__(self) -> GpuMeter:  # noqa: PYI034
        self.busy: list[float] = []
        self.memory: list[float] = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)
        self.thread.start()
        return self

    def sample(self) -> None:
        command = [
            "nvidia-smi",
            "--query-gpu=utilization.gpu,memory.used",
            "--format=csv,noheader,nounits",
        ]
        while not self.stop.wait(0.5):
            try:
                output = subprocess.run(
                    command, check=False, capture_output=True, text=True, timeout=5
                ).stdout
                busy, memory = output.split(",")
                self.busy.append(float(busy))
                self.memory.append(float(memory))
            except (OSError, ValueError, subprocess.SubprocessError):
                continue

    def __exit__(self, *_: object) -> None:
        self.stop.set()
        self.thread.join()


async def main() -> None:
    target = Path(sys.argv[1])
    report = json.loads(target.read_text("utf-8")) if target.exists() else {}
    components = registry(
        Corpus(),
        providers=tuple(llama(port, "m", output_cap=128) for port in (11436, 11440)),
        provider_names=("Qwen2.5-0.5B", "Qwen3-4B"),
    )
    questions = cases()
    for label in sys.argv[2:]:
        engine = Engine(components)
        policy = "strong" if label == "strong" else "dynamic"
        results = []
        start = time.monotonic()
        with GpuMeter() as gpu:
            for index, case in enumerate(questions):
                run = await engine.infer(
                    case["q"],
                    budget=BUDGET,
                    policy=policy,
                    id=str(index),
                    use_history=label == "learning",
                )
                if label == "learning":
                    from neuroroute.learning import learn_routes

                    learn_routes(run, engine.learned)
                usage = run["usage"]
                results.append(
                    {
                        "kind": case["kind"],
                        "correct": run["status"] == "accepted"
                        and correct(case, run["answer"]),
                        "path": [g["nodes"][-1]["id"] for g in run["graphs"]],
                        "strategy": run["graphs"][0]["rationale"]["strategy"]
                        if run["graphs"]
                        else None,
                        "tokens": usage["tokens"],
                        "ms": round(usage["elapsed_ms"]),
                        "cost": usage["estimated_api_cost_usd"],
                        "models": usage["models"],
                        "certainty": run["verification"].get("confidence"),
                        "estimate": run["verification"].get("expected_correctness"),
                        "calibrated": run["verification"].get("calibrated_probability"),
                    }
                )
        seconds = time.monotonic() - start
        times = sorted(item["ms"] for item in results)
        load = sum(gpu.busy) / max(1, len(gpu.busy))
        report[label] = {
            "n": len(results),
            "correct": sum(item["correct"] for item in results),
            "by_dataset": {
                kind: sum(r["correct"] for r in results if r["kind"] == kind)
                for kind in dict.fromkeys(case["kind"] for case in questions)
            },
            "tokens": sum(item["tokens"] for item in results),
            "model_calls": sum(item["models"] for item in results),
            "cost_usd": round(sum(item["cost"] for item in results), 6),
            "mean_ms": round(sum(times) / len(times)),
            "p50_ms": times[len(times) // 2],
            "p95_ms": times[int(0.95 * len(times))],
            "gpu_mean_percent": round(load, 1),
            "gpu_busy_seconds": round(load / 100 * seconds, 1),
            "gpu_memory_mb": max(gpu.memory, default=None),
            "results": results,
        }
        target.write_text(json.dumps(report, indent=1), "utf-8")
        print(label, {k: v for k, v in report[label].items() if k != "results"})


if __name__ == "__main__":
    asyncio.run(main())
