"""Evaluate paraphrase retrieval and abstention with a local embedding model."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path, PureWindowsPath

from neuroroute.components import Component, Corpus, registry
from neuroroute.embeddings import EmbeddingIndex
from neuroroute.engine import Budget, Engine
from neuroroute.llama import installed_llama_models

CASES = (
    ("which service caters to conversational traffic?", "routing#1"),
    ("which service is responsible for live inquiries?", "routing#1"),
    ("how long are run records kept?", "retention#1"),
    ("what is the log storage duration?", "retention#1"),
    ("where do offline jobs get processed?", "compute#1"),
    ("what service processes workloads in bulk?", "compute#1"),
    ("distance from Earth to Jupiter", None),
    ("recipe for wild blueberry muffins", None),
    ("interactive requests", "routing#1"),
    ("execution metadata retention policy", "retention#1"),
    ("batch compute tier", "compute#1"),
)


async def evaluate(port: int) -> dict[str, object]:
    (provider,) = installed_llama_models((port,))
    corpus = Corpus()
    index = EmbeddingIndex(corpus, *provider)
    lexical = registry(corpus)
    neural = lexical | {
        "retrieve-neural": Component(
            "retrieve-neural", (), "evidence", index.retrieve, 0.99, 450, 4, timeout=12
        )
    }
    comparison = {}
    for policy, components in (("lexical", lexical), ("hybrid", neural)):
        engine = Engine(components)
        rows = []
        for question, expected in CASES:
            result = await engine.infer(
                "Docs: " + question, budget=Budget(timeout_ms=24000)
            )
            sources = result["sources"]
            correct = (
                result["status"] == "abstained"
                if expected is None
                else result["status"] == "accepted" and sources == (expected,)
            )
            rows.append(
                {
                    "question": question,
                    "expected_source": expected,
                    "sources": sources,
                    "status": result["status"],
                    "correct": correct,
                    "usage": result["usage"],
                }
            )
        comparison[policy] = {
            "success": sum(bool(row["correct"]) for row in rows),
            "n": len(rows),
            "cases": rows,
        }
    return {
        "embedding_model": PureWindowsPath(provider[1]).name,
        "policies": comparison,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=11437)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(evaluate(args.port))
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
