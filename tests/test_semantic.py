import asyncio
from dataclasses import replace

import pytest

from neuroroute.calibration import Calibration
from neuroroute.components import Component, Corpus, Output, registry
from neuroroute.engine import Budget, Engine
from neuroroute.semantic import attach_verifier, claim_pairs


def test_semantic_verifier_is_in_budgeted_graph_and_calibrates_one_claim():
    async def draft(facts, deps, tokens, timeout):
        assert facts.semantic_grounding
        return Output(
            "answer",
            "[routing#1] Relay serves interactive traffic.",
            deps[0].sources,
            deps[0].score,
            10,
        )

    def classifier(pairs, limit):
        assert pairs == [
            (
                "The NeuroRoute handbook states that Relay handles interactive requests.",
                "Relay serves interactive traffic.",
            )
        ]
        assert limit >= 25
        return [{"entailment": 0.95, "contradiction": 0.02, "neutral": 0.03}], 25

    components = registry(Corpus())
    components["generator"] = Component(
        "generator", ("evidence",), "answer", draft, 1.0, family="model"
    )
    attach_verifier(components, classifier)
    calibration = Calibration("semantic_entailment", 0.0, ((1.0, 0.88),))
    engine = Engine(components, calibration=calibration)
    result = asyncio.run(engine.infer("Docs: interactive requests", profile="quality"))
    assert result["status"] == "accepted"
    assert result["graphs"][0]["nodes"][-1]["id"] == "semantic-verifier"
    assert result["verification"]["calibrated_entailment_probability"] == 0.88
    assert result["usage"]["models"] == 2
    assert result["usage"]["tokens"] == 35
    limited = asyncio.run(
        engine.infer(
            "Docs: interactive requests", profile="quality", budget=Budget(models=1)
        )
    )
    assert limited["status"] == "accepted"
    assert limited["graphs"][0]["nodes"][-1]["id"] == "extract-evidence"
    assert limited["usage"]["models"] == 0


@pytest.mark.parametrize(
    ("entailment", "contradiction", "check"),
    [
        (0.01, 0.98, "semantic_contradiction"),
        (0.82, 0.01, "semantic_support_insufficient"),
    ],
)
def test_replans_without_exposing_rejected_claim(entailment, contradiction, check):
    async def draft(facts, deps, tokens, timeout):
        return Output(
            "answer",
            "[routing#1] Relay never serves interactive traffic.",
            deps[0].sources,
            deps[0].score,
        )

    def classifier(pairs, limit):
        return [
            {
                "entailment": entailment,
                "contradiction": contradiction,
                "neutral": 1 - entailment - contradiction,
            }
        ], 25

    components = registry(Corpus())
    components["generator"] = Component(
        "generator", ("evidence",), "answer", draft, 1.0, family="model"
    )
    attach_verifier(components, classifier)
    result = asyncio.run(
        Engine(components).infer("Docs: interactive requests", profile="quality")
    )
    assert result["status"] == "accepted"
    assert any(event.get("checks") == [check] for event in result["trace"])
    assert "never serves" not in str(result)
    assert result["graphs"][-1]["nodes"][-1]["id"] == "extract-evidence"


def test_invalid_citation_or_unattributed_claim_is_rejected():
    evidence = Output("evidence", "[right#1] Premise.")
    assert not claim_pairs("[wrong#1] Claim.", evidence)
    assert not claim_pairs("[right#1] Claim.\nUnattributed extra claim.", evidence)
    assert claim_pairs("[right#1] Claim.", evidence) == [("Premise.", "Claim.")]


def test_failed_extractive_answer_replans_to_independent_verifier():
    async def incomplete(facts, deps, tokens, timeout):
        return Output("answer", "Missing attribution")

    async def draft(facts, deps, tokens, timeout):
        return Output(
            "answer",
            "[routing#1] Relay serves interactive traffic.",
            deps[0].sources,
            deps[0].score,
        )

    def classifier(pairs, limit):
        assert len(pairs) == 1
        return [{"entailment": 0.95, "contradiction": 0.02, "neutral": 0.03}], 25

    components = registry(Corpus())
    components.pop("retrieve-wide")
    components["extract-evidence"] = replace(
        components["extract-evidence"], quality=1.0, run=incomplete
    )
    components["generator"] = Component(
        "generator", ("evidence",), "answer", draft, 1.0, family="model"
    )
    attach_verifier(components, classifier)
    run = asyncio.run(Engine(components).infer("Docs: interactive requests"))
    assert run["status"] == "accepted"
    assert [graph["nodes"][-1]["id"] for graph in run["graphs"]] == [
        "extract-evidence",
        "semantic-verifier",
    ]
    assert any(event.get("checks") == ["invalid_citations"] for event in run["trace"])
    assert run["verification"]["semantic_entailment"] == 0.95
