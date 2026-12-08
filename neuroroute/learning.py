"""Contextual bandit that decides which model gets the first try.

Each arm is a logistic model with one weight and one precision per signal
(Thompson sampling, Chapelle and Li 2011). It learns whether a small model's
answer will be good enough to keep, and how often a released answer is right.
Signals describe the shape of a question, so no question text is stored.
"""

from __future__ import annotations

import json
import math
import random
import re
from functools import lru_cache
from pathlib import Path
from typing import cast

from .components import STOP, Component
from .intent import TRAINING

Weights = dict[tuple[str, str], tuple[float, float]]

PRIOR = Path(__file__).with_name("first_try.json")
PRECISION = 2.0
# Old observations fade, so the bandit follows a change in what people ask.
MAX_PRECISION = 20.0
# An arm decides nothing until it has learned at least this much.
MIN_PRECISION = PRECISION + 2
# Answers kept from the small model were right this much less often than the
# large model's on the same development questions (39 against 41 of 49).
KEPT_LOSS = 0.04
# Accuracy a cheaper plan may lose, and what a second counts against a dollar.
TOLERANCE = {"speed": 0.10, "balanced": 0.05}
TIME_WEIGHT = {"speed": 1.0, "balanced": 0.1}
TYPICAL_TOKENS = 60.0
WORD = re.compile(r"[a-z0-9]+")
QUESTION = ("who", "when", "where", "which", "why", "how", "what")
PAST = frozenset({"did", "was", "were", "played", "won", "wrote"})


@lru_cache(maxsize=1)
def familiar() -> frozenset[str]:
    return frozenset(WORD.findall(TRAINING.read_text(encoding="utf-8").lower()))


@lru_cache(maxsize=1)
def prior() -> dict[str, dict[str, dict[str, list[float]]]]:
    return json.loads(PRIOR.read_text(encoding="utf-8"))


def signals(text: str) -> tuple[str, ...]:
    words = WORD.findall(text.lower())
    rare = sum(word not in familiar() and word not in STOP for word in words)
    found = ["bias", f"rare={min(4, rare)}", f"words={min(12, len(text.split()))}"]
    found += [word for word in QUESTION if word in words][:1]
    if any(character.isupper() for character in text[1:]):
        found.append("capitals")
    if any(character.isdigit() for character in text):
        found.append("digits")
    if PAST & set(words):
        found.append("past")
    return tuple(found)


def answer_signals(confidence: float, agreement: float | None) -> tuple[str, ...]:
    found: tuple[str, ...] = ("bias", f"confidence={min(9, int(confidence * 10))}")
    if confidence >= 0.95:
        found += ("sure",)
    if agreement is None:
        return found
    level = "full" if agreement >= 0.99 else "part" if agreement >= 0.5 else "none"
    return (*found, f"agreement={level}")


def same_answer(question: str, first: str, second: str) -> float:
    """Overlap of two answers, ignoring the words both copy from the question."""
    asked = set(WORD.findall(question.lower())) | STOP
    left = set(WORD.findall(first.lower())) - asked
    right = set(WORD.findall(second.lower())) - asked
    return len(left & right) / min(len(left), len(right)) if left and right else 0.0


def arm(component: Component, target: str) -> str:
    return f"{(component.model_name or component.id).lower()}|{target}"


def weight(learned: Weights, name: str, signal: str) -> tuple[float, float]:
    if (name, signal) in learned:
        return learned[name, signal]
    model, target = name.rsplit("|", 1)
    for start, targets in prior().items():
        if model.startswith(start):
            known = targets.get(target, {}).get(signal)
            return (known[0], known[1]) if known else (0.0, PRECISION)
    return 0.0, PRECISION


def predict(
    learned: Weights,
    name: str,
    found: tuple[str, ...],
    rng: random.Random | None = None,
) -> float | None:
    """Chance of success, or a draw from its posterior. None without experience."""
    if weight(learned, name, "bias")[1] < MIN_PRECISION:
        return None
    total = 0.0
    for signal in found:
        mean, precision = weight(learned, name, signal)
        total += rng.gauss(mean, precision**-0.5) if rng else mean
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, total))))


def observe(
    learned: Weights, name: str, found: tuple[str, ...], success: bool
) -> Weights:
    known = {signal: weight(learned, name, signal) for signal in found}
    total = sum(mean for mean, _ in known.values())
    chance = 1 / (1 + math.exp(-max(-30.0, min(30.0, total))))
    updated: Weights = {}
    for signal, (mean, precision) in known.items():
        precision = min(MAX_PRECISION, precision + max(0.05, chance * (1 - chance)))
        updated[name, signal] = (mean + (success - chance) / precision, precision)
    learned.update(updated)
    return updated


def plans(
    learned: Weights,
    text: str,
    profile: str,
    first: Component,
    second: Component,
    latency: tuple[float, float],
    rng: random.Random | None,
) -> list[dict[str, object]] | None:
    """Compare the execution plans for a short open question, best plan first.

    Accuracy, cost and time are relative to asking the stronger model directly.
    The cheapest plan within the profile's accuracy tolerance wins.
    """
    found = signals(text)
    kept = predict(learned, arm(first, profile), found)
    if kept is None or profile not in TOLERANCE:
        return None
    if rng:
        # Only trying the small model teaches anything, so a draw can add a try
        # but never takes one away.
        kept = max(kept, predict(learned, arm(first, profile), found, rng) or 0.0)
    same = predict(learned, arm(first, "same"), found) or 0.0

    def price(item: Component) -> float:
        tokens, _ = learned.get((arm(item, "tokens"), "mean"), (TYPICAL_TOKENS, 0))
        return tokens * item.usd_per_1k_tokens

    cost = price(first) / price(second) if price(second) else 1.0
    time = latency[0] / max(1.0, latency[1])
    result = [
        (first.id, kept * (1 - KEPT_LOSS) + (1 - kept) * same, cost, time),
        (
            f"{first.id}>{second.id}",
            1 - KEPT_LOSS * kept,
            cost + 1 - kept,
            time + 1 - kept,
        ),
        (second.id, 1.0, 1.0, 1.0),
    ]
    ranked = sorted(
        result,
        key=lambda item: (
            item[1] < 1 - TOLERANCE[profile],
            item[2] + TIME_WEIGHT[profile] * item[3],
        ),
    )
    return [
        {
            "plan": name,
            "relative_accuracy": round(accuracy, 4),
            "relative_cost": round(dollars, 4),
            "relative_time": round(seconds, 4),
            "chance_first_answer_kept": round(kept, 4),
        }
        for name, accuracy, dollars, seconds in ranked
    ]


def learn_routes(outcome: dict[str, object], learned: Weights) -> Weights:
    """Update the bandit from one finished execution."""
    updated: Weights = {}
    for event in cast(list[dict], outcome["trace"]):
        if event["event"] == "first_try":
            found = tuple(event["signals"])
            updated |= observe(learned, event["arm"], found, event["kept"])
        elif event["event"] == "second_opinion":
            found = tuple(event["signals"])
            same = event["agreement"] >= 0.99
            updated |= observe(learned, event["arm"], found, same)
        elif event["event"] == "model_tokens":
            key = (event["arm"], "mean")
            mean, count = learned.get(key, (TYPICAL_TOKENS, 0.0))
            learned[key] = (0.9 * mean + 0.1 * event["tokens"], count + 1)
            updated[key] = learned[key]
    return updated


def learn_feedback(
    outcome: dict[str, object], correct: bool, learned: Weights
) -> Weights:
    """Update the bandit from a person's verdict on the released answer."""
    updated: Weights = {}
    trace = cast(list[dict], outcome["trace"])
    released = cast(dict, outcome["verification"]).get("calibrated_probability")
    for event in trace:
        if event["event"] == "answer_estimate" and event["probability"] == released:
            updated |= observe(learned, event["arm"], tuple(event["signals"]), correct)
    for event in trace:
        if event["event"] == "first_try" and event["kept"] and not correct:
            updated |= observe(learned, event["arm"], tuple(event["signals"]), False)
    return updated
