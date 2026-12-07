"""Regression tests for the defects NR-001 to NR-021 found by the December audit."""

import asyncio
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from neuroroute import api
from neuroroute.api import create_app
from neuroroute.components import (
    MODEL_TIERS,
    Corpus,
    Output,
    analyze,
    registry,
)
from neuroroute.engine import Budget, Engine
from neuroroute.health import COOLDOWN_SECONDS, FAILURES, REPROBE_SECONDS
from neuroroute.llama import complete_sentences
from neuroroute.storage import Store, learn

COMPLEX = "Explain why the sky looks blue during the day but red at sunset."
EASY = "What is the capital of France?"


class Model:
    """Scripted provider that records how often it was called."""

    def __init__(self, text="An answer.", confidence=0.9, delay=0.0, error=None):
        self.text, self.confidence = text, confidence
        self.delay, self.error, self.calls = delay, error, 0

    async def __call__(self, facts, deps, tokens, timeout):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return Output(
            "answer",
            self.text,
            deps[0].sources if deps else (),
            deps[0].score if deps else 0,
            10,
            token_confidence=self.confidence,
        )


def engine(*models, corpus=None, history=None):
    return Engine(registry(corpus or Corpus(), providers=models), history)


def ask(target, text, **options):
    return asyncio.run(target.infer(text, **options))


def final_models(result):
    return [graph["nodes"][-1]["id"] for graph in result["graphs"]]


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.sqlite", "")) as value:
        yield value


# NR-001: every configured model is registered.
@pytest.mark.parametrize("count", range(5))
def test_every_discovered_model_is_registered(tmp_path, monkeypatch, count):
    ports = tuple(range(21000, 21000 + count))
    monkeypatch.setenv("NEUROROUTE_LLAMA_PORTS", ",".join(map(str, ports)))
    monkeypatch.setattr(
        api,
        "installed_llama_models",
        lambda wanted: tuple((port, f"m{port}") for port in wanted),
    )
    with TestClient(create_app(tmp_path / "test.sqlite", "")) as value:
        ids = {item["id"] for item in value.get("/v1/components").json()}
    assert {f"model-{index}" for index in range(5) if f"model-{index}" in ids} == {
        f"model-{index}" for index in range(count)
    }


@pytest.mark.parametrize(
    ("names", "tiers"),
    [
        (("SmolLM2-135M-Q4.gguf", "SmolLM2-1.7B-Q4.gguf"), (0, 2)),
        (("SmolLM2-360M.gguf", "SmolLM2-1.7B.gguf"), (1, 2)),
        (("qwen2.5:1.5b", "qwen2.5:7b"), (0, 1)),
        (("first", "second"), (0, 1)),
    ],
)
def test_missing_tier_keeps_the_other_priors(names, tiers):
    components = registry(Corpus(), providers=(Model(), Model()), provider_names=names)
    assert [components[f"model-{index}"].quality for index in range(2)] == [
        MODEL_TIERS[tier][0] for tier in tiers
    ]


# NR-002 and provider recovery.
def test_one_slow_observation_does_not_lock_a_model_out():
    target = engine(Model(), Model(), history={("analysis", "model-1"): (8010, 0.72)})
    assert final_models(ask(target, COMPLEX)) == ["model-1"]


def test_circuit_opens_then_one_probe_restores_the_provider():
    broken, healthy = Model(error=OSError()), Model()
    target = engine(healthy, broken)
    now = [0.0]
    target.health.clock = lambda: now[0]
    for _ in range(FAILURES):
        assert ask(target, COMPLEX)["status"] == "accepted"
    assert target.health.state("model-1") == "open"
    result = ask(target, COMPLEX)
    assert broken.calls == FAILURES and final_models(result) == ["model-0"]
    assert any(event["event"] == "provider_skipped" for event in result["trace"])
    # A failed probe waits twice as long.
    now[0] = COOLDOWN_SECONDS + 1
    ask(target, COMPLEX)
    assert broken.calls == FAILURES + 1
    assert target.health.snapshot("model-1")["retry_in_seconds"] == 2 * COOLDOWN_SECONDS
    broken.error = None
    now[0] += 2 * COOLDOWN_SECONDS + 1
    assert final_models(ask(target, COMPLEX)) == ["model-1"]
    assert target.health.state("model-1") == "closed"


def test_only_one_request_probes_a_recovering_provider():
    slow, healthy = Model(error=OSError()), Model()
    target = engine(healthy, slow)
    now = [0.0]
    target.health.clock = lambda: now[0]
    for _ in range(FAILURES):
        ask(target, COMPLEX)
    now[0] = COOLDOWN_SECONDS + 1
    slow.error, slow.delay = None, 0.05

    async def together():
        return await asyncio.gather(*(target.infer(COMPLEX) for _ in range(4)))

    results = asyncio.run(together())
    assert slow.calls == FAILURES + 1
    assert all(result["status"] == "accepted" for result in results)


def test_cancelled_probe_is_returned():
    model = Model(error=OSError())
    target = engine(model)
    now = [0.0]
    target.health.clock = lambda: now[0]
    for _ in range(FAILURES):
        ask(target, COMPLEX)
    now[0] = COOLDOWN_SECONDS + 1
    model.error, model.delay = None, 5

    async def cancel():
        task = asyncio.create_task(target.infer(COMPLEX))
        await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(cancel())
    assert target.health.available("model-0")


def test_slow_but_answering_provider_is_not_a_fault():
    async def streaming(facts, deps, tokens, timeout):
        facts.provider_usage.responded = True
        await asyncio.sleep(5)

    target = engine(streaming)
    for _ in range(FAILURES + 1):
        result = ask(target, EASY, budget=Budget(timeout_ms=600))
        event = next(e for e in result["trace"] if e.get("status") == "timed_out")
        assert event["failure"] == "deadline"
        assert learn(result, target.history) == {}
    assert target.health.state("model-0") == "closed"


def test_all_providers_paused_is_reported():
    target = engine(Model(error=OSError()))
    for _ in range(FAILURES):
        ask(target, COMPLEX)
    assert ask(target, COMPLEX)["reason"] == "providers_unavailable"


def test_providers_are_tracked_without_learned_history():
    model = Model(error=OSError())
    target = engine(model)
    for _ in range(FAILURES + 2):
        ask(target, COMPLEX, use_history=False)
    assert model.calls == FAILURES


# NR-003: a hung model leaves time for another one, and limits hold.
def test_hung_model_leaves_time_for_a_fallback():
    result = ask(
        engine(Model("fast"), Model(delay=9), Model(delay=9)),
        COMPLEX,
        budget=Budget(timeout_ms=4500),
    )
    assert result["answer"] == "fast"
    assert result["usage"]["elapsed_ms"] < 4700


def test_default_deadline_follows_the_request_and_explicit_limits_win(client):
    def limit(text, **budget):
        body = {"text": text, "budget": budget}
        return client.post("/v1/inference", json=body).json()["budget"]["timeout_ms"]

    assert limit("2 + 2") < limit(EASY) < limit(COMPLEX)
    assert limit(COMPLEX, units=10) == limit(COMPLEX)
    assert limit(COMPLEX, timeout_ms=8000) == 8000


def test_cut_off_text_ends_at_a_sentence():
    assert complete_sentences("One is done. Two is not") == "One is done."
    assert complete_sentences("Steps: 1. Mix it. 2. Bake") == "Steps: 1. Mix it."
    assert complete_sentences("no sentence end") == "no sentence end"


# NR-004: an earlier usable answer survives a failed escalation.
def test_earlier_answer_survives_a_failed_escalation():
    result = ask(
        engine(Model("Paris.", 0.6), Model(error=OSError())), EASY, profile="speed"
    )
    assert (result["status"], result["answer"]) == ("accepted", "Paris.")
    assert result["reason"] == "best_earlier_answer_released"
    assert result["verification"]["status"] == "unverified"


def test_larger_but_much_less_sure_answer_does_not_replace_the_first():
    result = ask(engine(Model(), Model("Paris.", 0.7), Model("Lyon?", 0.31)), EASY)
    assert result["answer"] == "Paris."


def test_surer_larger_answer_replaces_the_first():
    result = ask(engine(Model(), Model("Lyon.", 0.5), Model("Paris.", 0.9)), EASY)
    assert result["answer"] == "Paris."


def test_answers_below_the_release_floor_are_never_retained():
    result = ask(engine(*(Model("noise", 0.1) for _ in range(3))), EASY)
    assert (result["status"], result["answer"]) == ("abstained", None)


def test_rejected_grounded_answer_is_not_retained():
    components = registry(Corpus(), providers=(Model("[routing#1] Invented."),))
    del components["extract-evidence"]
    result = ask(Engine(components), "Docs: which tier handles interactive requests?")
    assert (result["status"], result["answer"]) == ("abstained", None)


# NR-005: a model being sure of itself is not verification.
def test_confident_model_answer_is_not_marked_verified():
    result = ask(engine(Model("Lyon.", 0.99), Model()), EASY, profile="speed")
    check = result["verification"]
    assert (check["status"], check["method"]) == ("unverified", "token_confidence")
    assert result["reason"] == "answer_released_unverified"


# NR-006
def test_failing_model_is_avoided_and_tried_again_later():
    healthy, recovered = Model(), Model()
    target = engine(healthy, recovered, history={("analysis", "model-1"): (100.0, 0.0)})
    now = [0.0]
    target.health.clock = lambda: now[0]
    target.health.started = 0.0
    result = ask(target, COMPLEX)
    assert final_models(result) == ["model-0"]
    now[0] = REPROBE_SECONDS + 1
    result = ask(target, COMPLEX)
    assert final_models(result) == ["model-1"]
    learn(result, target.history)
    now[0] += 1
    assert final_models(ask(target, COMPLEX)) == ["model-1"]


# NR-007, NR-008, NR-018 and NR-019
@pytest.mark.parametrize(
    "question",
    [
        "docs: who founded NeuroRoute?",
        "docs: what is the handbook policy on remote work?",
        "docs: is Relay available in Europe?",
    ],
)
def test_unanswerable_document_question_abstains(question):
    assert ask(engine(), question)["status"] == "abstained"


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("docs: which tier deals with interactive requests", "Relay"),
        ("docs: handbook rule on metadata retention", "30 days"),
    ],
)
def test_reworded_handbook_questions_are_still_answered(question, expected):
    result = asyncio.run(Engine(registry(Corpus())).infer(question))
    assert result["status"] == "accepted" and expected in result["answer"]


def test_conflicting_and_two_part_questions_use_both_sources():
    corpus = Corpus(
        {"a": "The refund window is 30 days.", "b": "The refund window is 90 days."}
    )
    result = ask(engine(corpus=corpus), "docs: what is the refund window?")
    assert set(result["sources"]) == {"a#1", "b#1"}
    result = ask(
        engine(),
        "docs: Which tier handles interactive requests and which is the batch compute tier?",
    )
    assert set(result["sources"]) == {"routing#1", "compute#1"}


@pytest.mark.parametrize(
    ("text", "question"),
    [
        ("The refund window is 30 days, see [policy#2].", "what is the refund window?"),
        ("रिफंड की अवधि तीस दिन है", "रिफंड की अवधि"),
    ],
)
def test_bracketed_and_hindi_documents_are_answerable(text, question):
    result = ask(engine(corpus=Corpus({"a": text})), "docs: " + question)
    assert result["answer"] == f"[a#1] {text}"


# NR-010
def test_automatic_profile_quotes_the_handbook_without_a_model():
    model = Model()
    question = "Which tier handles interactive requests?"
    result = ask(engine(model, model), question, profile="auto")
    assert "Relay" in result["answer"] and model.calls == 0


@pytest.mark.parametrize("timeout_ms", [8000, 24000, 90000])
def test_spare_time_does_not_buy_a_model_call_for_a_quotable_answer(timeout_ms):
    async def reply(facts, evidence):
        return Output("answer", "unused", tokens=1)

    engine = Engine(registry(Corpus(), providers=(reply, reply, reply)))
    result = asyncio.run(
        engine.infer(
            "docs: which tier handles interactive requests?",
            budget=Budget(timeout_ms=timeout_ms),
        )
    )
    assert result["status"] == "accepted" and result["usage"]["models"] == 0


# NR-011, NR-012 and NR-016
@pytest.mark.parametrize(
    "text",
    [
        "what is 5 + 5 and who wrote Dracula",
        "add 3 and 4 then tell me a joke",
        "do not calculate 5 + 5, just say hello",
        "Is relay faster than zeus?",
        "555-1234",
        "2024-25",
    ],
)
def test_partial_or_false_tool_matches_stay_on_the_model_path(text):
    assert analyze(text).task in ("general", "analysis")


@pytest.mark.parametrize("text", ["5-3", "100-20", "what is 4 + 4?", "add 3 and 4"])
def test_real_arithmetic_still_uses_the_calculator(text):
    assert analyze(text).task == "arithmetic"


# NR-014, NR-015, NR-017, NR-020 and NR-021
def test_locked_database_keeps_the_answer(tmp_path):
    path = tmp_path / "locked.sqlite"
    with TestClient(create_app(path, "")) as value:
        lock = sqlite3.connect(path)
        lock.execute("BEGIN IMMEDIATE")
        try:
            result = value.post("/v1/inference", json={"text": "2 + 2"}).json()
        finally:
            lock.rollback()
            lock.close()
    assert result["answer"] == "4"


def test_json_answer_may_be_a_list_but_not_empty():
    question = "Return three programming languages as valid JSON"
    good = ask(engine(Model(json.dumps({"answer": ["Go", "C"]}))), question)
    assert good["status"] == "accepted"
    assert good["verification"]["status"] == "unverified"
    assert ask(engine(Model('{"answer": []}')), question)["status"] == "abstained"


def test_foreign_host_needs_a_token_or_permission(tmp_path, monkeypatch, client):
    headers = {"host": "evil.example:8000"}
    assert client.get("/v1/metrics", headers=headers).status_code == 421
    assert client.get("/health", headers={"host": "127.0.0.1:8000"}).status_code == 200
    monkeypatch.setenv("NEUROROUTE_ALLOWED_HOSTS", "evil.example")
    with TestClient(create_app(tmp_path / "other.sqlite", "")) as value:
        assert value.get("/v1/metrics", headers=headers).status_code == 200
    monkeypatch.delenv("NEUROROUTE_ALLOWED_HOSTS")
    with TestClient(create_app(tmp_path / "token.sqlite", "key")) as value:
        assert value.get("/health", headers=headers).status_code == 200


def test_unknown_route_uses_the_error_shape(client):
    response = client.get("/v1/nope")
    assert response.status_code == 404 and response.json() == {"error": "Not Found"}


def test_old_executions_are_pruned(tmp_path):
    path = tmp_path / "old.sqlite"
    store = Store(path)
    store.save({"id": "old"}, {})
    store.save({"id": "new"}, {})
    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE executions SET saved_at = datetime('now', '-31 days') WHERE id = 'old'"
        )
    store = Store(path)
    assert store.get("old") is None and store.get("new") == {"id": "new"}


# Comparison baselines and explanations
def test_baseline_run_is_fixed_and_does_not_teach_the_router(tmp_path):
    with TestClient(create_app(tmp_path / "fixed.sqlite", "")) as value:
        target = value.app.state.engine = engine(Model("small"), Model("large"))
        body = {"text": "What is 2 + 2?", "policy": "strong"}
        fixed = value.post("/v1/inference", json=body).json()
        assert fixed["answer"] == "large" and fixed["usage"]["models"] == 1
        assert target.history == {}
        routed = value.post("/v1/inference", json={"text": "What is 2 + 2?"}).json()
        assert routed["answer"] == "4" and routed["usage"]["models"] == 0
        assert "calculator" in routed["explanation"][0]
        assert value.get("/v1/components").json()[-1]["health"]["state"] == "closed"


def test_explanations_describe_failures_and_retries(tmp_path):
    with TestClient(create_app(tmp_path / "why.sqlite", "")) as value:
        value.app.state.engine = engine(Model("Paris.", 0.5), Model(error=OSError()))
        notes = " ".join(
            value.post("/v1/inference", json={"text": EASY, "profile": "speed"}).json()[
                "explanation"
            ]
        )
    assert "token confidence low" in notes
    assert "model-1 failed (connection)" in notes
    assert "best earlier one was released" in notes


def test_easy_requests_start_on_the_first_capable_model():
    small, medium, large = Model(), Model(confidence=0.5), Model()
    result = ask(engine(small, medium, large), EASY)
    assert final_models(result) == ["model-1", "model-2"]
    assert final_models(ask(engine(small, medium), EASY)) == ["model-1"]
    assert final_models(ask(engine(small, medium, large), EASY, profile="speed")) == [
        "model-0"
    ]


def test_multiple_choice_goes_to_the_strongest_model():
    question = "Which city is in Peru?\nA) Lima\nB) Quito\nC) Bogota\nD) La Paz"
    assert analyze(question).task == "analysis"
    assert final_models(ask(engine(Model(), Model(), Model()), question)) == ["model-2"]
