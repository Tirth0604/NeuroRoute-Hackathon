import asyncio

import pytest

from neuroroute.components import Component, Corpus, Output, registry
from neuroroute.engine import Budget, Engine


@pytest.mark.parametrize(
    ("prompt", "draft", "answer", "check"),
    [
        (
            "Docs: What time does loading start [yard#1]?",
            "[yard#1] Loading ends at 15:00.",
            "[yard#1] Loading starts at 07:30.",
            "answer_relevance_insufficient",
        ),
        (
            "Docs: What time does loading start [yard#1]? How many crates does the dock hold [dock#1]?",
            "[yard#1] Loading starts at 07:30.",
            "[yard#1] Loading starts at 07:30.\n[dock#1] The dock holds four crates.",
            "requested_source_missing",
        ),
        (
            "Docs: What time does unloading start [yard#1]?",
            "[yard#1] Loading starts at 07:30.",
            None,
            "answer_relevance_insufficient",
        ),
    ],
)
def test_valid_quote_must_address_named_question(prompt, draft, answer, check):
    async def generate(facts, deps, tokens, timeout):
        evidence = deps[0]
        return Output("answer", draft, evidence.sources, evidence.score)

    components = registry(
        Corpus(
            {
                "yard": "Loading starts at 07:30. Loading ends at 15:00.",
                "dock": "The dock holds four crates. The dock closes at 17:00.",
            }
        )
    )
    components["draft"] = Component(
        "draft", ("evidence",), "answer", generate, 1, family="model"
    )
    result = asyncio.run(Engine(components).infer(prompt, "quality", Budget(models=1)))
    assert result["graphs"][0]["nodes"][-1]["id"] == "draft"
    assert any(event.get("checks") == [check] for event in result["trace"])
    if answer is None:
        assert result["status"] == "abstained"
        assert result["answer"] is None
    else:
        assert result["status"] == "accepted"
        assert set(result["answer"].splitlines()) == set(answer.splitlines())
        assert result["graphs"][-1]["nodes"][-1]["id"] == "extract-evidence"
