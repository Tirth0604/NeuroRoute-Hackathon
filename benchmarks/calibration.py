"""Fit lexical knowledge calibration and score a disjoint fixture corpus."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from neuroroute.calibration import Sample, fit, metrics
from neuroroute.components import Corpus, registry
from neuroroute.engine import Engine

TRAIN = {
    "day": ("daylight shift", "settlement reviews", "Ibis"),
    "night": ("overnight shift", "fraud escalations", "Kestrel"),
    "remote": ("remote desk", "merchant disputes", "Heron"),
}
TEST = {
    "eastern": ("eastern region", "weather alerts", "Arbor"),
    "western": ("western region", "road closures", "Cedar"),
    "coastal": ("coastal region", "harbor notices", "Willow"),
}


async def collect(
    topics: dict[str, tuple[str, str, str]],
) -> tuple[list[Sample], list[dict[str, object]]]:
    corpus = Corpus(
        {
            key: f"{team} handles {requests} for the {context}."
            for key, (context, requests, team) in topics.items()
        }
    )
    engine = Engine(registry(corpus))
    samples = []
    rows = []
    for key, (context, requests, team) in topics.items():
        cases = (
            (f"Who handles {requests}?", True),
            (f"{context} {requests}", True),
            (f"Which team handles {requests} for the {context}?", True),
            (f"Team for {requests} assigned to {context}", True),
            (f"What is the annual budget for {requests}?", False),
            (f"How many employees work on {requests} at the {context}?", False),
            (f"When did {team} begin handling {requests} for the {context}?", False),
            (
                f"What is the compensation policy for staff who handle {requests}?",
                False,
            ),
        )
        for question, should_find in cases:
            outcome = await engine.infer("Docs: " + question)
            verification = outcome["verification"]
            score = (
                verification.get("confidence")
                if isinstance(verification, dict)
                else None
            )
            accepted = outcome["status"] == "accepted"
            label = should_find and outcome["sources"] == (f"{key}#1",)
            rows.append(
                {
                    "question": question,
                    "expected_source": f"{key}#1" if should_find else None,
                    "predicted_sources": outcome["sources"],
                    "accepted": accepted,
                    "confidence": score,
                    "correct_if_accepted": label if accepted else None,
                }
            )
            if accepted and isinstance(score, float):
                samples.append((score, label))
    return samples, rows


async def evaluate() -> dict[str, object]:
    training, training_rows = await collect(TRAIN)
    heldout, heldout_rows = await collect(TEST)
    calibration = fit("knowledge", training)
    predictions = [
        (calibration.predict("knowledge", score), label, score)
        for score, label in heldout
    ]
    mapped = [
        (score if probability is None else probability, label)
        for probability, label, score in predictions
    ]
    return {
        "scope": "accepted lexical extractive knowledge answers on synthetic fixture corpora",
        "calibration": calibration.json(),
        "training": {"accepted": len(training), "cases": training_rows},
        "heldout": {
            "accepted": len(heldout),
            "cases": heldout_rows,
            "mapped_scores": sum(
                probability is not None for probability, _, _ in predictions
            ),
            "raw": metrics(heldout),
            "mapped": metrics(mapped),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(evaluate())
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
