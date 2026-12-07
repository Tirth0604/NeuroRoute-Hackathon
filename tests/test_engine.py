import asyncio
import time
from dataclasses import replace
from itertools import pairwise

import pytest

from neuroroute.components import (
    Component,
    Corpus,
    Output,
    analyze,
    arithmetic,
    registry,
)
from neuroroute.engine import Budget, Engine, Ledger, Node, execute, validate, verify


def infer(text, **kwargs):
    return asyncio.run(Engine(registry(Corpus())).infer(text, **kwargs))


@pytest.mark.parametrize(
    ("prompt", "answer", "task"),
    [
        ("calculate: 6 * (4 + 3)", "42", "arithmetic"),
        ("lookup: relay", "18 ms", "lookup"),
        (
            "docs: interactive requests",
            "[routing#1] The NeuroRoute handbook states that Relay handles interactive requests.",
            "knowledge",
        ),
    ],
)
def test_local_routes(prompt, answer, task):
    result = infer(prompt)
    assert (result["answer"], result["task"]) == (answer, task)
    assert result["status"] == "accepted"


@pytest.mark.parametrize(
    "expression", ["2**100", "__import__('os')", "()", "4/0", "2 +"]
)
def test_calculator_rejects_invalid_expressions(expression):
    with pytest.raises((ValueError, ArithmeticError)):
        arithmetic(expression)


def test_budget_and_unsupported_modality():
    assert infer("1 + 2", budget=Budget(units=1))["reason"] == "no_feasible_graph"
    assert infer("1 + 2", budget=Budget(tools=0))["reason"] == "no_feasible_graph"
    assert infer("1 + 2", modality="image")["status"] == "unsupported"
    assert infer("Write a letter")["reason"] == "no_eligible_graph"
    assert infer("Describe a medical diagnosis")["status"] == "abstained"


def test_validation():
    components = registry(Corpus())
    facts = analyze("1+2")
    with pytest.raises(ValueError, match="contract"):
        validate(
            (Node("calculator"), Node("extract-record", ("calculator",))),
            components,
            facts,
        )
    with pytest.raises(ValueError, match="unauthorized"):
        validate(
            (Node("catalog"), Node("extract-record", ("catalog",))), components, facts
        )
    with pytest.raises(ValueError, match="cyclic_or_unordered"):
        validate(
            (Node("extract-arithmetic", ("calculator",)), Node("calculator")),
            components,
            facts,
        )
    with pytest.raises(ValueError, match="missing_component"):
        validate((Node("missing"),), components, facts)
    with pytest.raises(ValueError, match="duplicate_or_empty"):
        validate((), components, facts)


def test_verification_checks_structure_and_attribution():
    facts = analyze("docs: return JSON about interactive requests")
    assert verify(Output("answer", "invalid", ("routing#1",), 0.9), facts)[1] == [
        "invalid_json"
    ]
    assert verify(
        Output("answer", '{"answer": "[unknown#1]"}', ("routing#1",), 0.9), facts
    )[1] == ["invalid_citations"]
    assert verify(
        Output("answer", '{"answer": "[routing#1]"}', ("routing#1",), 0.1), facts
    )[1] == ["weak_retrieval_match"]


def test_failed_verification_changes_model_within_budget():
    async def invalid(*args):
        return Output("answer", "invalid json", tokens=10)

    async def valid(*args):
        return Output("answer", '{"answer": "42"}', tokens=20)

    components = {
        "light": Component("light", (), "answer", invalid, 0.85, family="model"),
        "strong": Component(
            "strong", (), "answer", valid, 0.8, units=4, family="model"
        ),
    }
    engine = Engine(components)
    result = asyncio.run(engine.infer("Give me a JSON result"))
    assert result["status"] == "accepted"
    assert [graph["nodes"][0]["id"] for graph in result["graphs"]] == [
        "light",
        "strong",
    ]
    assert result["usage"]["tokens"] == 30
    assert (
        asyncio.run(engine.infer("Give me a JSON result", budget=Budget(models=1)))[
            "status"
        ]
        == "abstained"
    )
    assert (
        asyncio.run(engine.infer("Give me a JSON result", budget=Budget(revisions=0)))[
            "status"
        ]
        == "abstained"
    )


def test_independent_nodes_execute_concurrently():
    async def scenario():
        first = asyncio.Event()
        second = asyncio.Event()

        async def left(*args):
            first.set()
            await second.wait()
            return Output("left", "a")

        async def right(*args):
            second.set()
            await first.wait()
            return Output("right", "b")

        async def join(facts, deps, tokens, timeout):
            return Output("answer", "".join(value.text for value in deps))

        components = {
            "left": Component("left", (), "left", left, 1, timeout=0.2),
            "right": Component("right", (), "right", right, 1, timeout=0.2),
            "join": Component("join", ("left", "right"), "answer", join, 1),
        }
        graph = (Node("left"), Node("right"), Node("join", ("left", "right")))
        facts = replace(analyze("example"), required=("left", "right"))
        result = await execute(
            graph, components, Ledger(Budget()), facts, {}, lambda _: None
        )
        assert result and result.text == "ab"

    asyncio.run(scenario())


def test_timeout_and_fallback():
    async def slow(*args):
        await asyncio.sleep(1)
        return Output("answer", "late")

    async def fallback(*args):
        return Output("answer", "fallback")

    engine = Engine(
        {
            "slow": Component("slow", (), "answer", slow, 1, timeout=0.02),
            "fast": Component("fast", (), "answer", fallback, 0.8),
        }
    )
    start = time.monotonic()
    result = asyncio.run(engine.infer("example"))
    assert time.monotonic() - start < 0.8
    assert result["answer"] == "fallback"
    assert any(event.get("status") == "timed_out" for event in result["trace"])


def test_empty_retrieval_stops_without_trying_the_same_index_again():
    result = infer("Docs: comets")
    assert (result["status"], result["reason"]) == ("abstained", "no_matching_evidence")
    assert len(result["graphs"]) == 1


def test_full_policy_runs_the_most_expensive_graph():
    result = infer("Docs: which tier handles interactive requests?", policy="full")
    assert result["graphs"][0]["nodes"][0]["id"] == "retrieve-wide"
    assert len(result["graphs"]) == 1


def test_model_tokens_are_priced(monkeypatch):
    async def generate(facts, deps, tokens, timeout):
        return Output("answer", "A short answer.", tokens=200)

    components = registry(Corpus())
    components["generator"] = Component(
        "generator", (), "answer", generate, 0.9, family="model", usd_per_1k_tokens=0.5
    )
    result = asyncio.run(Engine(components).infer("Write a letter"))
    assert result["usage"]["estimated_api_cost_usd"] == 0.1
    monkeypatch.setenv("NEUROROUTE_MODEL_PRICES", "0.001,-1")
    with pytest.raises(ValueError):
        registry(Corpus())


def test_directory_corpus_indexes_markdown_with_the_handbook(tmp_path):
    (tmp_path / "guides").mkdir()
    (tmp_path / "guides" / "On Call.md").write_text(
        "Pager rotations change every Monday at noon.", encoding="utf-8"
    )
    corpus = Corpus.from_directory(tmp_path)
    assert "guides-on-call" in corpus.chunks and "routing" in corpus.chunks
    result = asyncio.run(
        Engine(registry(corpus)).infer("Docs: when do pager rotations change?")
    )
    assert result["sources"] == ("guides-on-call#1",)


def cascade_registry(
    small_answers, large_answer="Paris is the capital of France.", confidence=None
):
    calls = []
    answers = iter(small_answers)

    def provider(name, reply, token_confidence=None):
        async def generate(facts, deps, tokens, timeout):
            calls.append((name, facts.sample))
            text = reply() if callable(reply) else reply
            return Output("answer", text, tokens=10, token_confidence=token_confidence)

        return generate

    components = registry(
        Corpus(),
        providers=(
            provider("small", lambda: next(answers), confidence),
            provider("large", large_answer),
        ),
    )
    return components, calls


def test_disagreeing_small_samples_escalate_to_the_larger_model():
    components, calls = cascade_registry(["Paris.", "It is Lyon."])
    result = asyncio.run(
        Engine(components).infer("What is the capital of France?", profile="speed")
    )
    assert calls == [("small", 0), ("small", 1), ("large", 0)]
    assert result["status"] == "accepted" and result["answer"].startswith("Paris")
    assert result["graphs"][0]["rationale"]["strategy"] == "cascade"
    assert result["graphs"][1]["nodes"][-1]["id"] == "model-1"
    check = next(
        event for event in result["trace"] if event.get("agreement") is not None
    )
    assert check["event"] == "self_check" and check["agreement"] == 0
    assert result["usage"]["models"] == 3


def test_agreeing_small_samples_stop_without_the_larger_model():
    components, calls = cascade_registry(["Paris.", "The capital is Paris."])
    result = asyncio.run(
        Engine(components).infer("What is the capital of France?", profile="speed")
    )
    assert [name for name, _ in calls] == ["small", "small"]
    assert result["verification"]["method"] == "self_consistency"
    assert result["answer"] == "Paris."


def test_cascade_needs_budget_for_the_check_and_escalation():
    components, _ = cascade_registry(["Paris.", "Lyon."])
    result = asyncio.run(
        Engine(components).infer(
            "What is the capital of France?", profile="speed", budget=Budget(models=2)
        )
    )
    assert result["graphs"][0]["rationale"]["strategy"] == "utility"
    assert "self_check" not in {event["event"] for event in result["trace"]}


def test_confident_small_answer_needs_no_second_sample():
    components, calls = cascade_registry(["Paris."], confidence=0.93)
    result = asyncio.run(
        Engine(components).infer("What is the capital of France?", profile="speed")
    )
    assert calls == [("small", 0)]
    assert result["verification"]["method"] == "token_confidence"
    assert result["usage"]["models"] == 1
    check = next(e for e in result["trace"] if e["event"] == "self_check")
    assert check["token_confidence"] == 0.93


def test_unsure_small_answer_escalates_without_a_second_sample():
    components, calls = cascade_registry(["Lyon."], confidence=0.41)
    result = asyncio.run(
        Engine(components).infer("What is the capital of France?", profile="speed")
    )
    assert calls == [("small", 0), ("large", 0)]
    assert result["answer"].startswith("Paris")
    assert result["usage"]["models"] == 2
    failed = next(e for e in result["trace"] if e["event"] == "verification")
    assert failed["checks"] == ["token_confidence_low"]


def test_three_model_tiers_rise_in_quality_and_price():
    async def generate(facts, deps, tokens, timeout):
        return Output("answer", "ok", tokens=1)

    components = registry(Corpus(), providers=(generate, generate, generate))
    tiers = [components[f"model-{index}"] for index in range(3)]
    for lower, higher in pairwise(tiers):
        assert lower.quality < higher.quality
        assert lower.usd_per_1k_tokens < higher.usd_per_1k_tokens
        assert lower.units < higher.units


def test_unsure_answers_climb_through_each_model_tier():
    calls = []

    def provider(name, text, confidence):
        async def generate(facts, deps, tokens, timeout):
            calls.append(name)
            return Output("answer", text, tokens=10, token_confidence=confidence)

        return generate

    components = registry(
        Corpus(),
        providers=(
            provider("small", "Lyon.", 0.4),
            provider("medium", "Maybe Lyon.", 0.5),
            provider("large", "Paris is the capital of France.", 0.9),
        ),
    )
    result = asyncio.run(
        Engine(components).infer("What is the capital of France?", profile="speed")
    )
    assert calls == ["small", "medium", "large"]
    assert result["answer"].startswith("Paris")
    assert result["usage"]["models"] == 3


def test_complex_requests_start_on_the_strongest_affordable_model():
    calls = []

    def provider(name):
        async def generate(facts, deps, tokens, timeout):
            calls.append(name)
            return Output(
                "answer", "Rayleigh scattering.", tokens=10, token_confidence=0.9
            )

        return generate

    components = registry(
        Corpus(), providers=(provider("small"), provider("medium"), provider("large"))
    )
    text = "Explain why the sky looks blue during the day but red at sunset."
    asyncio.run(Engine(components).infer(text))
    assert calls == ["large"]
    calls.clear()
    # Without time for the largest model the middle one is the strongest choice.
    asyncio.run(Engine(components).infer(text, budget=Budget(timeout_ms=3000)))
    assert calls == ["medium"]
