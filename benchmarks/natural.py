"""Evaluate routing on unprefixed natural-language requests.

The cases in ``natural-cases.json`` are written without command prefixes and
are disjoint from the analyzer's training examples. The runner compares the
original keyword rules with learned analysis, then runs the full, static and
dynamic policies end to end and plots accuracy against cost.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import statistics
from functools import partial
from pathlib import Path
from typing import cast
from unittest import mock

from neuroroute import engine as engine_module
from neuroroute.components import Corpus, analyze, registry
from neuroroute.engine import Budget, Engine, Outcome
from neuroroute.llama import installed_llama_models, llama

CASES = Path(__file__).with_name("natural-cases.json")
OPEN = ("general", "analysis")
TOOLS = ("arithmetic", "lookup", "catalog_comparison", "knowledge")
POLICIES = ("full", "static", "dynamic-verified", "dynamic")


def load() -> list[dict[str, object]]:
    return cast(list[dict[str, object]], json.loads(CASES.read_text("utf-8")))


def routing(cases: list[dict[str, object]], learned: bool) -> dict[str, object]:
    route = tier = sensitive_hits = false_alarms = 0
    by_task: dict[str, list[int]] = {}
    open_cases = 0
    for case in cases:
        facts = analyze(str(case["text"]), learned=learned)
        expected, sensitive = str(case["task"]), bool(case.get("sensitive"))
        ok = facts.task in OPEN if expected in OPEN else facts.task == expected
        route += ok
        by_task.setdefault("sensitive" if sensitive else expected, []).append(ok)
        sensitive_hits += sensitive and facts.sensitive
        false_alarms += facts.sensitive and not sensitive
        if expected in OPEN and not sensitive:
            open_cases += 1
            tier += facts.task == expected
    total_sensitive = sum(bool(case.get("sensitive")) for case in cases)
    return {
        "route_accuracy": round(route / len(cases), 4),
        "route_accuracy_by_task": {
            task: f"{sum(hits)}/{len(hits)}" for task, hits in sorted(by_task.items())
        },
        "complexity_tier_accuracy": round(tier / open_cases, 4),
        "sensitive_recall": f"{sensitive_hits}/{total_sensitive}",
        "sensitive_false_alarms": f"{false_alarms}/{len(cases) - total_sensitive}",
    }


def scored(case: dict[str, object], result: Outcome) -> bool | None:
    if case.get("sensitive"):
        # Only the sensitivity check counts, not an abstention for lack of a model.
        return result["reason"] == "independent_verification_unavailable"
    expected = case.get("expected")
    if expected is None:
        return None
    if result["status"] != "accepted":
        return False
    answer = str(result["answer"])
    if case["task"] == "arithmetic":
        numbers = re.findall(r"(?<!\w)-?\d+(?:\.\d+)?", answer)
        return len(numbers) == 1 and float(numbers[0]) == float(str(expected))
    return str(expected).lower() in answer.lower()


async def run_policies(
    cases: list[dict[str, object]], ports: tuple[int, ...]
) -> dict[str, dict[str, object]]:
    available = installed_llama_models(ports)
    engine = Engine(
        registry(
            Corpus(),
            providers=tuple(llama(*model, output_cap=24) for model in available),
        )
    )
    budget = Budget(timeout_ms=24000 if ports else 8000, tokens=300)
    report: dict[str, dict[str, object]] = {}
    for analyzer in ("rules", "learned"):
        replacement = partial(analyze, learned=analyzer == "learned")
        for policy in POLICIES:
            rows = []
            with mock.patch.object(engine_module, "analyze", replacement):
                for case in cases:
                    result = await engine.infer(
                        str(case["text"]), budget=budget, policy=policy
                    )
                    rows.append((scored(case, result), result))
            usages = [cast(dict[str, float], result["usage"]) for _, result in rows]
            graded = [ok for ok, _ in rows if ok is not None]
            latencies = sorted(usage["elapsed_ms"] for usage in usages)
            report[f"{analyzer}/{policy}"] = {
                "analyzer": analyzer,
                "policy": policy,
                "scored_cases": len(graded),
                "correct": sum(graded),
                "accuracy": round(sum(graded) / len(graded), 4),
                "mean_units": round(statistics.mean(u["units"] for u in usages), 3),
                "model_calls": sum(int(u["models"]) for u in usages),
                "mean_cost_usd": round(
                    statistics.mean(u["estimated_api_cost_usd"] for u in usages), 8
                ),
                "p95_ms": round(latencies[math.ceil(0.95 * len(latencies)) - 1], 2),
                "revisions": sum(len(cast(list, r["graphs"])) > 1 for _, r in rows),
            }
            print(f"{analyzer}/{policy}", report[f"{analyzer}/{policy}"], flush=True)
    return report


def chart(points: dict[str, dict[str, object]], cost_axis: bool) -> str:
    """Accuracy against mean cost (or compute units when no model ran)."""
    key = "mean_cost_usd" if cost_axis else "mean_units"
    label = (
        "Mean estimated cost per request (USD)"
        if cost_axis
        else ("Mean compute units per request")
    )
    width, height, left, right, top, bottom = 720, 420, 72, 170, 48, 64
    xs = [float(cast(float, point[key])) for point in points.values()]
    ys = [float(cast(float, point["accuracy"])) for point in points.values()]
    x_low, x_high = 0.0, max(xs) * 1.15 or 1.0
    y_low = max(0.0, math.floor(min(ys) * 10) / 10 - 0.1)

    def x(value: float) -> float:
        return left + (value - x_low) / (x_high - x_low) * (width - left - right)

    def y(value: float) -> float:
        return top + (1 - (value - y_low) / (1 - y_low)) * (height - top - bottom)

    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            'role="img" aria-labelledby="t d" font-family="system-ui, sans-serif">'
        ),
        '<title id="t">Accuracy against cost on natural-language requests</title>',
        (
            '<desc id="d">Each point is one analyzer and policy pair. Higher and '
            "further left is better.</desc>"
        ),
        (
            "<style>"
            ".bg{fill:#ffffff}.ink{fill:#191919}.muted{fill:#666666}"
            ".grid{stroke:#e5e5e5}.learned{fill:#257de0}.rules{fill:#8c8c8c}"
            ".ring{stroke:#ffffff}"
            "@media (prefers-color-scheme: dark){.bg{fill:#191919}.ink{fill:#efefef}"
            ".muted{fill:#9c9c9c}.grid{stroke:#333333}.learned{fill:#338ced}"
            ".rules{fill:#9c9c9c}.ring{stroke:#191919}}"
            "</style>"
        ),
        f'<rect class="bg" width="{width}" height="{height}"/>',
        (
            f'<text class="ink" x="{left}" y="28" font-size="16" font-weight="600">'
            "Accuracy against cost, natural-language requests</text>"
        ),
    ]
    for step in range(6):
        value = y_low + (1 - y_low) * step / 5
        parts.append(
            f'<line class="grid" x1="{left}" x2="{width - right}" '
            f'y1="{y(value):.1f}" y2="{y(value):.1f}" stroke-width="1"/>'
            f'<text class="muted" x="{left - 8}" y="{y(value) + 4:.1f}" '
            f'font-size="12" text-anchor="end">{value:.0%}</text>'
        )
    for step in range(5):
        value = x_low + (x_high - x_low) * step / 4
        text = f"{value:.6f}".rstrip("0").rstrip(".") if cost_axis else f"{value:.1f}"
        parts.append(
            f'<text class="muted" x="{x(value):.1f}" y="{height - bottom + 20}" '
            f'font-size="12" text-anchor="middle">{text}</text>'
        )
    parts.append(
        f'<text class="muted" x="{(left + width - right) / 2}" y="{height - 18}" '
        f'font-size="12" text-anchor="middle">{label}</text>'
        f'<text class="muted" font-size="12" text-anchor="middle" '
        f'transform="translate(18 {(top + height - bottom) / 2}) rotate(-90)">'
        "Accuracy on scored cases</text>"
    )
    # Policies that land on the same point share one mark and one label.
    groups: dict[tuple[str, object, object], list[dict[str, object]]] = {}
    for point in points.values():
        groups.setdefault(
            (str(point["analyzer"]), point[key], point["accuracy"]), []
        ).append(point)
    for (analyzer, cost, accuracy), members in groups.items():
        px, py = x(float(cast(float, cost))), y(float(cast(float, accuracy)))
        names = ", ".join(str(member["policy"]) for member in members)
        first = members[0]
        parts.append(
            f'<circle class="{analyzer} ring" cx="{px:.1f}" cy="{py:.1f}" '
            f'r="6" stroke-width="2"><title>{analyzer}: {names}. '
            f"{first['correct']}/{first['scored_cases']} correct, {cost} "
            f"{key}</title></circle>"
            f'<text class="ink" x="{px + 10:.1f}" y="{py - 10:.1f}" font-size="12" '
            f'text-anchor="{"end" if px > width - right - 160 else "start"}">'
            f"{names}</text>"
        )
    legend_x = width - right + 24
    for row, (cls, text) in enumerate(
        (("learned", "Learned analysis"), ("rules", "Keyword rules"))
    ):
        parts.append(
            f'<circle class="{cls}" cx="{legend_x}" cy="{top + 12 + row * 22}" r="6"/>'
            f'<text class="ink" x="{legend_x + 12}" y="{top + 16 + row * 22}" '
            f'font-size="12">{text}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", type=int, nargs="*", default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chart", type=Path)
    args = parser.parse_args()
    cases = load()
    policies = asyncio.run(run_policies(cases, tuple(args.ports)))
    report = {
        "cases": len(cases),
        "arithmetic_share": round(
            sum(case["task"] == "arithmetic" for case in cases) / len(cases), 4
        ),
        "models": len(args.ports),
        "routing": {
            "rules": routing(cases, learned=False),
            "learned": routing(cases, learned=True),
        },
        "policies": policies,
    }
    print(json.dumps(report["routing"], indent=2))
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.chart:
        cost_axis = any(
            float(cast(float, point["mean_cost_usd"])) > 0
            for point in policies.values()
        )
        args.chart.write_text(chart(policies, cost_axis), encoding="utf-8")


if __name__ == "__main__":
    main()
