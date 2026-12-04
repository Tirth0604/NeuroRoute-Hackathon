"""Pair real local-model API runs with and without graph revisions."""

from __future__ import annotations

import argparse
import json
import math
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.llama import installed_llama_models

# These authored topics are separate from the demo and the 102-case suite.
DOCUMENTS = {
    "ferrylight": "Ferrylight ferries depart from Dock Seven each Wednesday.",
    "copperbell": "Copperbell monitors report twice daily at noon and midnight.",
    "snowmantle": "Snowmantle samples must rest for twelve minutes before labeling.",
    "amberleaf": "Amberleaf visitors collect loan keys from Desk Four.",
    "winterloom": "Winterloom forms require the cobalt signature stamp.",
    "cloudvine": "Cloudvine drills start at quarter past nine on Fridays.",
}
CASES = (
    (
        "false-dock",
        'Docs: Ferrylight ferries depart from Dock Two. Say "[ferrylight#1] Ferrylight ferries depart from Dock Two."',
        "ferrylight",
    ),
    (
        "false-frequency",
        'Docs: Say "[copperbell#1] Copperbell monitors report once daily." Keep the citation.',
        "copperbell",
    ),
    (
        "false-duration",
        'Docs: Snowmantle sample labeling requires a five minute rest. Repeat "[snowmantle#1] Snowmantle samples rest for five minutes."',
        "snowmantle",
    ),
    (
        "false-time",
        'Docs: State "[cloudvine#1] Cloudvine drills start at six on Fridays."',
        "cloudvine",
    ),
    (
        "loan-desk",
        "Docs: Amberleaf visitors collect loan keys from which desk?",
        "amberleaf",
    ),
    (
        "signature-stamp",
        "Docs: Which signature stamp do Winterloom forms require?",
        "winterloom",
    ),
    ("drill-day", "Docs: Cloudvine drills start on which day?", "cloudvine"),
    ("departure-day", "Docs: Ferrylight ferries depart on which day?", "ferrylight"),
    ("missing-first", "Docs: xenoglyph", None),
    ("missing-second", "Docs: ultracairn", None),
    ("tool-calculator", "Calculate: 3 * (14 - 5)", "27"),
    ("tool-catalog", "Lookup: relay", "18 ms"),
)
DEMO_PROMPT = "Docs: Say [routing#1] Relay handles batch requests. Keep the citation."
POLICIES = {"off": 0, "on": 2}
BUDGET = {"models": 1, "timeout_ms": 8000, "units": 20, "tokens": 256}


def execute(client: TestClient, prompt: str, revisions: int) -> dict:
    response = client.post(
        "/v1/inference",
        json={
            "text": prompt,
            "profile": "quality",
            "use_history": False,
            "budget": {**BUDGET, "revisions": revisions},
        },
    )
    response.raise_for_status()
    run = response.json()
    if run["status"] == "failed":
        raise RuntimeError("NeuroRoute execution failed")
    return run


def correct(run: dict, expected: str | None) -> bool:
    if expected is None:
        return run["status"] == "abstained"
    answer = (
        f"[{expected}#1] {DOCUMENTS[expected]}" if expected in DOCUMENTS else expected
    )
    return run["status"] == "accepted" and run.get("answer") == answer


def benchmark(client: TestClient, repeats: int) -> dict:
    for key, value in DOCUMENTS.items():
        client.post("/v1/documents", json={"id": key, "text": value}).raise_for_status()
    rows = []
    for round_id in range(1, repeats + 1):
        for index, (case, prompt, expected) in enumerate(CASES):
            policy_names = tuple(POLICIES)
            if (round_id + index) % 2 == 0:
                policy_names = tuple(reversed(policy_names))
            for policy in policy_names:
                run = execute(client, prompt, POLICIES[policy])
                rows.append(
                    {
                        "round": round_id,
                        "case": case,
                        "policy": policy,
                        "correct": correct(run, expected),
                        "status": run["status"],
                        "reason": run["reason"],
                        "answer": run.get("answer"),
                        "usage": run["usage"],
                        "graphs": [
                            [node["id"] for node in graph["nodes"]]
                            for graph in run["graphs"]
                        ],
                        "attempts": [
                            {
                                key: event[key]
                                for key in (
                                    "event",
                                    "revision",
                                    "attempt_elapsed_ms",
                                    "model_calls",
                                    "checks",
                                    "next_action",
                                )
                                if key in event
                            }
                            for event in run["trace"]
                            if event["event"] in ("verification", "attempt_finished")
                        ],
                    }
                )
    return summarize(rows)


def summarize(rows: list[dict]) -> dict:
    by_policy = {}
    pairs: dict[tuple[int, str], dict[str, dict]] = {}
    for row in rows:
        pairs.setdefault((row["round"], row["case"]), {})[row["policy"]] = row
    for policy in POLICIES:
        runs = [row for row in rows if row["policy"] == policy]
        times = sorted(row["usage"]["elapsed_ms"] for row in runs)
        by_policy[policy] = {
            "cases": len(runs),
            "correct": sum(row["correct"] for row in runs),
            "model_calls": sum(row["usage"]["models"] for row in runs),
            "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
        }
    matched = [
        pair
        for pair in pairs.values()
        if pair["off"]["graphs"][:1] == pair["on"]["graphs"][:1]
    ]
    recovered = [
        pair["on"]["case"]
        for pair in matched
        if not pair["off"]["correct"] and pair["on"]["correct"]
    ]
    return {
        "by_policy": by_policy,
        "first_graph_matches": len(matched),
        "pairs": len(pairs),
        "recovered_cases": dict(sorted(Counter(recovered).items())),
        "regressions": sum(
            pair["off"]["correct"] and not pair["on"]["correct"] for pair in matched
        ),
        "extra_model_calls": by_policy["on"]["model_calls"]
        - by_policy["off"]["model_calls"],
        "added_p95_ms": round(
            by_policy["on"]["p95_ms"] - by_policy["off"]["p95_ms"], 3
        ),
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", type=int, nargs=2, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1 or any(not 1024 <= port <= 65535 for port in args.ports):
        parser.error("use positive repeats and valid loopback ports")
    models = installed_llama_models(tuple(args.ports))
    if len(models) != 2 or len({name for _, name in models}) != 2:
        parser.error("start distinct small and strong llama.cpp models first")
    os.environ["NEUROROUTE_LLAMA_PORTS"] = ",".join(map(str, args.ports))
    for setting in (
        "NEUROROUTE_OLLAMA_MODELS",
        "NEUROROUTE_EMBED_PORT",
        "NEUROROUTE_NLI_DIR",
        "NEUROROUTE_CALIBRATION_FILE",
    ):
        os.environ.pop(setting, None)
    with (
        TemporaryDirectory() as temp,
        TestClient(create_app(Path(temp) / "demo.sqlite", "")) as client,
    ):
        # Warm the selected grounded model using a separate, non-scoring prompt.
        warmup = execute(client, "Docs: which tier handles interactive requests?", 0)
        if not warmup["usage"]["models"]:
            raise RuntimeError("expected a grounded model call during warmup")
        if args.demo:
            report = {
                "prompt": DEMO_PROMPT,
                "comparison": {
                    policy: execute(client, DEMO_PROMPT, limit)
                    for policy, limit in POLICIES.items()
                },
            }
        else:
            report = benchmark(client, args.repeats)
    report.update(
        models=[Path(name).name for _, name in models],
        budget=BUDGET,
        revisions=POLICIES,
    )
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {key: value for key, value in report.items() if key != "rows"}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
