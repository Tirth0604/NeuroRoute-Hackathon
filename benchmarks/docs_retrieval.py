"""Measure lexical retrieval over the project's own documentation.

Indexes every Markdown file under docs/ next to the seed handbook, the same way
NEUROROUTE_CORPUS_DIR does, and reports whether the expected document is the
top match or among the top three. The questions reuse wording from each
document, so this checks the larger index works rather than paraphrase recall.
It also re-asks the handbook questions to detect interference from the docs.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from neuroroute.components import Corpus, registry
from neuroroute.engine import Engine

DOCS = Path(__file__).parents[1] / "docs"
CASES = (
    ("how are model tokens priced and estimated cost reported", "budget_optimization"),
    ("docker compose volume for sqlite and api token", "deployment"),
    (
        "executor schedules ready nodes and checks contract compatibility",
        "graph_execution",
    ),
    ("RouteLLM and FrugalGPT related work", "research"),
    ("risk when a local model is unavailable", "risk_register"),
    (
        "relevance check for source specific time and count questions",
        "confidence_model",
    ),
    ("bind to loopback and require token authorization", "security"),
    ("FastAPI Pydantic and Uvicorn provide schema checking", "tech_stack"),
    ("execution records store opaque ids and sanitized graph revisions", "data_model"),
    ("provider accounting and tool proposals decision", "adr-adr-003"),
    ("independent verifier support threshold", "adr-adr-004"),
    ("paired execution comparison changes only the revision budget", "adr-adr-005"),
    ("png text recognition through tesseract limitation", "known_limitations"),
    (
        "engine tests cover cycles broken dependencies and parallel branches",
        "testing_strategy",
    ),
    ("seeded benchmark generates 102 reference cases", "evaluation_framework"),
    ("request admission boundary validated payload and caller limits", "system_design"),
    ("learned request analysis naive bayes classifier", "adr-adr-008"),
    ("first-time walkthrough start-demo.cmd", "demo_guide"),
    ("bearer token and content-length for post bodies", "api_specification"),
    ("fixed inference pipeline spends the same resources", "project_overview"),
)
HANDBOOK = (
    ("Docs: which tier handles interactive requests?", "Relay"),
    ("Docs: execution metadata retention", "30 days"),
    ("Docs: batch compute tier", "Atlas"),
)


async def evaluate() -> dict[str, object]:
    corpus = Corpus.from_directory(DOCS)
    rows = []
    for question, expected in CASES:
        sources = [
            source.split("#")[0] for source in corpus.retrieve(question, 3).sources
        ]
        rows.append(
            {
                "question": question,
                "expected": expected,
                "top3": sources,
                "hit1": sources[:1] == [expected],
                "hit3": expected in sources,
            }
        )
    engine = Engine(registry(corpus))
    handbook = []
    for question, expected in HANDBOOK:
        result = await engine.infer(question)
        handbook.append(
            {
                "question": question,
                "status": result["status"],
                "correct": result["status"] == "accepted"
                and expected.lower() in str(result["answer"]).lower(),
            }
        )
    return {
        "documents": len(corpus.chunks),
        "chunks": sum(len(chunks) for chunks in corpus.chunks.values()),
        "hit_at_1": f"{sum(row['hit1'] for row in rows)}/{len(rows)}",
        "hit_at_3": f"{sum(row['hit3'] for row in rows)}/{len(rows)}",
        "handbook_still_correct": f"{sum(row['correct'] for row in handbook)}/{len(handbook)}",
        "cases": rows,
        "handbook": handbook,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(evaluate())
    print(
        {
            key: report[key]
            for key in (
                "documents",
                "chunks",
                "hit_at_1",
                "hit_at_3",
                "handbook_still_correct",
            )
        }
    )
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
