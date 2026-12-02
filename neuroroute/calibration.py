"""Fit and apply a scoped, monotonic confidence calibration mapping."""

from __future__ import annotations

import json
import math
from bisect import bisect_left
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

Sample = tuple[float, bool]


@dataclass(frozen=True)
class Calibration:
    task: str
    lower: float
    bins: tuple[tuple[float, float], ...]
    version: str = "isotonic-v1"

    def __post_init__(self) -> None:
        if self.version != "isotonic-v1" or not self.task or not self.bins:
            raise ValueError("invalid_calibration")
        previous_upper = -1.0
        previous_probability = 0.0
        for upper, probability in self.bins:
            if not (
                0 <= self.lower <= upper <= 1
                and upper > previous_upper
                and previous_probability <= probability <= 1
            ):
                raise ValueError("invalid_calibration")
            previous_upper, previous_probability = upper, probability

    def predict(self, task: str, score: float) -> float | None:
        if task != self.task or not self.lower <= score <= self.bins[-1][0]:
            return None
        index = bisect_left(self.bins, (score, -1.0))
        return self.bins[index][1]

    @classmethod
    def load(cls, path: Path) -> Calibration:
        with path.open("rb") as file:
            content = file.read(64_001)
        if len(content) > 64_000:
            raise ValueError("calibration_too_large")
        data = json.loads(content)["calibration"]
        return cls(
            task=data["task"],
            lower=float(data["lower"]),
            bins=tuple(
                (float(upper), float(probability))
                for upper, probability in data["bins"]
            ),
            version=data["version"],
        )

    def json(self) -> dict[str, object]:
        return asdict(self)


def fit(task: str, samples: list[Sample]) -> Calibration:
    if len(samples) < 12 or not 0 < sum(label for _, label in samples) < len(samples):
        raise ValueError("calibration_requires_both_outcomes")
    grouped: defaultdict[float, list[int]] = defaultdict(lambda: [0, 0])
    for score, label in samples:
        if not 0 <= score <= 1:
            raise ValueError("invalid_calibration_score")
        grouped[score][0] += 1
        grouped[score][1] += label
    blocks: list[tuple[float, int, int]] = []

    def probability(block: tuple[float, int, int]) -> float:
        return (block[2] + 1) / (block[1] + 2)

    for score, (count, successes) in sorted(grouped.items()):
        blocks.append((score, count, successes))
        while len(blocks) > 1 and probability(blocks[-2]) > probability(blocks[-1]):
            upper, right_count, right_successes = blocks.pop()
            _, left_count, left_successes = blocks.pop()
            blocks.append(
                (upper, right_count + left_count, right_successes + left_successes)
            )
    return Calibration(
        task, min(grouped), tuple((block[0], probability(block)) for block in blocks)
    )


def metrics(samples: list[Sample]) -> dict[str, float]:
    if not samples:
        raise ValueError("calibration_evaluation_empty")
    bins: defaultdict[int, list[Sample]] = defaultdict(list)
    for probability, label in samples:
        if not 0 <= probability <= 1:
            raise ValueError("invalid_calibration_score")
        bins[min(9, math.floor(probability * 10))].append((probability, label))
    return {
        "brier": sum((probability - label) ** 2 for probability, label in samples)
        / len(samples),
        "ece": sum(abs(sum(p - label for p, label in group)) for group in bins.values())
        / len(samples),
    }
