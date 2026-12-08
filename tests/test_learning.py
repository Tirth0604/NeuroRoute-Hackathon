import asyncio
import random

from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.components import Corpus, Output, registry
from neuroroute.engine import Engine
from neuroroute.learning import (
    arm,
    learn_feedback,
    learn_routes,
    observe,
    plans,
    predict,
    same_answer,
    signals,
)

QUESTION = "who played the villain in skyfall"


def two_models(confidence, names=("tiny-0.5b", "big-4b"), large="Javier Bardem."):
    calls = []

    def provider(name, text, certainty):
        async def generate(facts, deps, tokens, timeout):
            calls.append(name)
            return Output("answer", text, tokens=20, token_confidence=certainty)

        return generate

    components = registry(
        Corpus(),
        providers=(
            provider("small", "Daniel Craig.", confidence),
            provider("large", large, 0.97),
        ),
        provider_names=names,
    )
    return components, calls


def test_bandit_learns_to_skip_a_small_model_that_keeps_failing():
    components, calls = two_models(0.4)
    engine = Engine(components)
    for index in range(60):
        result = asyncio.run(engine.infer(QUESTION, id=str(index)))
        learn_routes(result, engine.learned)
    assert calls[:2] == ["small", "large"]
    assert calls[-12:].count("small") <= 3 and calls.count("large") == 60
    strategies = {"cascade", "predicted_escalation"}
    assert result["graphs"][0]["rationale"]["strategy"] in strategies
    # Without saved history nothing was learned, so it starts small again.
    calls.clear()
    asyncio.run(engine.infer(QUESTION, use_history=False))
    assert calls == ["small", "large"]


def test_bandit_keeps_a_small_model_that_succeeds():
    components, calls = two_models(0.99)
    engine = Engine(components)
    for index in range(60):
        result = asyncio.run(engine.infer(QUESTION, id=str(index)))
        learn_routes(result, engine.learned)
    assert calls[-20:].count("small") >= 17


def test_measured_prior_skips_the_small_model_on_rare_names_only():
    names = ("qwen2.5-0.5b-instruct-q4_k_m.gguf", "Qwen3-4B-Instruct-2507-Q4_K_M.gguf")
    components, _ = two_models(0.4, names)
    small, large = components["model-0"], components["model-1"]

    def best(text):
        ranked = plans({}, text, "balanced", small, large, (1400, 4000), None)
        assert {item["plan"] for item in ranked} == {
            "model-0",
            "model-1",
            "model-0>model-1",
        }
        return ranked[0]["plan"]

    assert best("who sang it must have been love originally") == "model-1"
    assert best("what is the capital of france") == "model-0>model-1"


def test_second_model_agreement_changes_the_calibrated_probability():
    names = ("qwen2.5-0.5b", "qwen3-4b")
    estimates = []
    for large in ("It was Daniel Craig.", "Javier Bardem."):
        components, calls = two_models(0.8, names, large)
        # The quality profile always asks for the second opinion.
        result = asyncio.run(
            Engine(components).infer(QUESTION, profile="quality", use_history=False)
        )
        assert calls == ["small", "large"]
        estimates.append(result["verification"]["calibrated_probability"])
    assert estimates[0] > estimates[1] + 0.15
    assert same_answer(QUESTION, "The villain in Skyfall.", "Skyfall villain: X") == 0


def test_signals_store_no_question_words():
    found = signals("Does my neighbour Zaphod owe 500 dollars?")
    assert not any("zaphod" in item or "neighbour" in item for item in found)
    assert {"capitals", "digits"} <= set(found)


def test_negative_feedback_lowers_the_chance_of_keeping_small_answers():
    components, _ = two_models(0.99)
    engine = Engine(components)
    name = arm(components["model-0"], "balanced")
    for _ in range(30):
        observe(engine.learned, name, signals(QUESTION), True)
    result = asyncio.run(engine.infer(QUESTION))
    before = predict(engine.learned, name, signals(QUESTION), None)
    learn_feedback(result, True, engine.learned)
    assert predict(engine.learned, name, signals(QUESTION)) == before
    learn_feedback(result, False, engine.learned)
    assert predict(engine.learned, name, signals(QUESTION)) < before
    assert predict({}, name, signals(QUESTION), random.Random(1)) is None


def test_feedback_is_saved_once_and_survives_a_restart(tmp_path, monkeypatch):
    path = tmp_path / "runs.db"
    with TestClient(create_app(path)) as client:
        components, _ = two_models(0.99)
        client.app.state.engine = Engine(components)
        run = client.post("/v1/inference", json={"text": QUESTION}).json()
        url = f"/v1/executions/{run['id']}/feedback"
        assert client.post(url, json={"correct": "no"}).status_code == 422
        assert client.post(url, json={"correct": False}).status_code == 204
        assert client.post(url, json={"correct": False}).status_code == 409
        missing = client.post("/v1/executions/none/feedback", json={"correct": True})
        assert missing.status_code == 404
        learned = dict(client.app.state.engine.learned)
    with TestClient(create_app(path)) as client:
        assert learned and client.app.state.engine.learned == learned
