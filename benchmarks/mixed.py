"""Repeat routing comparisons on real media, tools, and underspecified requests."""

import argparse
import base64
import hashlib
import json
import platform
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from benchmarks.vision_smoke import png
from neuroroute.api import create_app
from neuroroute.engine import Budget


def run(repeats: int, audio: Path, vision: bool = False) -> dict:
    audio_bytes = audio.read_bytes()
    cases = [
        (
            "audio",
            "Transcribe the clip.",
            "audio",
            base64.b64encode(audio_bytes).decode(),
            "what your country can do",
        ),
        ("arithmetic", "Calculate: 17 * 19", "text", None, "323"),
        ("catalog", "Compare latency: relay, atlas", "text", None, "lower by 44 ms"),
        ("ambiguous_catalog", "Compare latency: relay", "text", None, None),
        ("ambiguous_document", "Docs: How long is it?", "text", None, None),
    ]
    if vision:
        cases.extend(
            [
                (
                    "red",
                    "Name the only color. One word.",
                    "vision",
                    png((255, 0, 0)),
                    "red",
                ),
                (
                    "blue",
                    "Name the only color. One word.",
                    "vision",
                    png((0, 0, 255)),
                    "blue",
                ),
            ]
        )
    rows = []
    with (
        TemporaryDirectory() as directory,
        TestClient(create_app(Path(directory) / "mixed.sqlite", "")) as client,
    ):
        engine = client.app.state.engine
        required = {"transcribe-wav", "vision-model"} if vision else {"transcribe-wav"}
        if missing := required - engine.registry.keys():
            raise RuntimeError(
                f"Missing benchmark providers: {', '.join(sorted(missing))}"
            )
        assert client.portal is not None

        async def measure(text, modality, data, policy):
            return await engine.infer(
                text,
                modality=modality,
                attachment=base64.b64decode(data) if data else None,
                budget=Budget(timeout_ms=30000, tokens=2048),
                policy=policy,
            )

        for index in range(repeats):
            policies = (
                ("static", "dynamic") if index % 2 == 0 else ("dynamic", "static")
            )
            for policy in policies:
                for name, text, modality, data, expected in cases:
                    outcome = client.portal.call(measure, text, modality, data, policy)
                    actual = (outcome["answer"] or "").casefold().strip()
                    success = (
                        outcome["status"] == "abstained"
                        if expected is None
                        else outcome["status"] == "accepted" and expected in actual
                    )
                    rows.append(
                        {
                            "repeat": index + 1,
                            "policy": policy,
                            "case": name,
                            "expected": expected,
                            "answer": outcome["answer"],
                            "status": outcome["status"],
                            "correct": success,
                            "usage": outcome["usage"],
                            "reason": outcome["reason"],
                        }
                    )
    summary = {}
    for policy in ("static", "dynamic"):
        subset = [row for row in rows if row["policy"] == policy]
        latencies = [row["usage"]["elapsed_ms"] for row in subset]
        summary[policy] = {
            "successes": sum(row["correct"] for row in subset),
            "cases": len(subset),
            "median_ms": statistics.median(latencies),
            "mean_ms_by_repeat": [
                round(
                    statistics.mean(
                        row["usage"]["elapsed_ms"]
                        for row in subset
                        if row["repeat"] == index + 1
                    ),
                    3,
                )
                for index in range(repeats)
            ],
        }
    return {
        "repeats": repeats,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "audio_sha256": hashlib.sha256(audio_bytes).hexdigest(),
        "vision": vision,
        "summary": summary,
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--audio",
        type=Path,
        required=True,
        help="The documented short JFK PCM WAV fixture",
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--vision", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error("At least two repetitions are required")
    report = run(args.repeats, args.audio, args.vision)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
