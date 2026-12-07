import asyncio
import json
import sqlite3
import threading
import time

from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.components import Component, Corpus, Output, registry
from neuroroute.engine import Engine


def test_demo_replay_available_without_providers(tmp_path, monkeypatch):
    for setting in (
        "NEUROROUTE_LLAMA_PORTS",
        "NEUROROUTE_OLLAMA_MODELS",
        "NEUROROUTE_VISION_PORT",
        "NEUROROUTE_WHISPER_PORT",
        "NEUROROUTE_OCR_COMMAND",
    ):
        monkeypatch.delenv(setting, raising=False)
    with TestClient(create_app(tmp_path / "offline.sqlite", "")) as client:
        assert client.get("/v1/demo/status").json() == {
            "text": "setup_required",
            "vision": "setup_required",
            "ocr": "setup_required",
            "audio": "setup_required",
            "replay": True,
        }
        replay = client.get("/v1/demo/replay").json()["comparison"]
        assert replay["off"]["status"] == "abstained"
        assert replay["on"]["status"] == "accepted"
        assert "routing#1" in replay["on"]["answer"]


def test_auto_profile_routes_simple_complex_and_named_sources(tmp_path, monkeypatch):
    from neuroroute import api

    monkeypatch.setenv("NEUROROUTE_LLAMA_PORTS", "11435,11436")
    monkeypatch.setattr(
        api,
        "installed_llama_models",
        lambda ports: tuple(
            (port, "C:/test-weights/small.gguf" if port == 11435 else "large.gguf")
            for port in ports
        ),
    )

    def provider(port, model):
        async def answer(facts, deps, tokens, timeout):
            if deps:
                return Output(
                    "answer",
                    "[routing#1] The NeuroRoute handbook states that Relay handles interactive requests.",
                    deps[0].sources,
                    deps[0].score,
                )
            return Output("answer", "A model response.", tokens=20)

        return answer

    monkeypatch.setattr(api, "llama", provider)
    with TestClient(create_app(tmp_path / "auto.sqlite", "")) as client:

        def ask(text, **fields):
            response = client.post(
                "/v1/inference",
                json={"text": text, "profile": "auto", "use_history": False, **fields},
            )
            assert response.status_code == 200
            return response.json()

        math = ask("What is 2 + 2?")
        assert math["answer"] == "4" and math["usage"]["models"] == 0
        easy = ask("What is the capital of France?", profile="speed")
        harder = ask("Explain how to structure a large software system.")
        assert easy["graphs"][0]["rationale"]["profile"] == "speed"
        assert easy["graphs"][0]["nodes"][-1]["model_name"] == "small.gguf"
        assert harder["graphs"][0]["nodes"][-1]["model_name"] == "large.gguf"
        # Two agreeing samples avoid an escalation but do not verify the answer.
        assert easy["reason"] == "answer_released_unverified"
        assert easy["verification"]["status"] == "unverified"
        assert easy["verification"]["method"] == "self_consistency"
        assert easy["verification"]["confidence"] == 1
        assert easy["usage"]["models"] == 2 and len(easy["graphs"]) == 1
        assert "test-weights" not in str(easy)
        assert (
            client.post(
                "/v1/documents",
                json={"id": "shift", "text": "The night shift starts at ten."},
            ).status_code
            == 201
        )
        grounded = ask(
            "Docs: [shift#1] interactive requests",
            profile="quality",
            budget={"models": 1},
        )
        assert grounded["answer"] == "[shift#1] The night shift starts at ten."
        assert any(
            event.get("checks") == ["requested_source_missing"]
            for event in grounded["trace"]
        )
        assert client.get("/v1/metrics").json()["verification_attempted"] == 2


def test_recovery_comparison_keeps_first_graph_and_isolates_history(tmp_path):
    async def unsupported(facts, dependencies, tokens, timeout):
        evidence = dependencies[0]
        return Output(
            "answer",
            "[routing#1] Atlas handles interactive requests.",
            evidence.sources,
            evidence.score,
            32,
        )

    path = tmp_path / "recovery.sqlite"
    app = create_app(path, "")
    with TestClient(app) as client:
        components = registry(Corpus(), providers=(unsupported, unsupported))
        history = {("knowledge", "model-1-grounded"): (1400.0, 0.0)}
        app.state.engine = Engine(components, history)
        body = {
            "text": "Docs: which tier handles interactive requests?",
            "profile": "quality",
            "use_history": False,
            "budget": {"models": 1},
        }
        runs = []
        for revisions in (0, 2):
            response = client.post(
                "/v1/inference",
                json={**body, "budget": {"models": 1, "revisions": revisions}},
            )
            assert response.status_code == 200
            runs.append(response.json())
        off, on = runs
        assert off["status"] == "abstained"
        assert off["reason"] == "revision_budget_exhausted"
        assert on["status"] == "accepted" and "[routing#1]" in on["answer"]
        assert off["graphs"][0]["nodes"] == on["graphs"][0]["nodes"]
        assert off["graphs"][0]["nodes"][-1]["id"] == "model-1-grounded"
        assert on["graphs"][-1]["nodes"][-1]["id"] == "extract-evidence"
        assert off["verification"]["checks"] == ["citation_quote_mismatch"]
        attempts = [
            event for event in on["trace"] if event["event"] == "attempt_finished"
        ]
        assert [(event["revision"], event["model_calls"]) for event in attempts] == [
            (0, 1),
            (1, 0),
        ]
        assert all(event["attempt_elapsed_ms"] >= 0 for event in attempts)
        assert all("Atlas handles interactive" not in str(run) for run in runs)
        assert history == {("knowledge", "model-1-grounded"): (1400.0, 0.0)}
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM executions").fetchone()[0] == 2


def test_parallel_catalog_analysis_and_tool_budget(tmp_path):
    with TestClient(create_app(tmp_path / "comparison.sqlite")) as client:
        body = {"text": "Compare latency: relay, atlas"}
        run = client.post("/v1/inference", json=body).json()
        assert run["status"] == "accepted"
        assert run["answer"] == "relay: 18 ms. atlas: 62 ms. relay is lower by 44 ms."
        assert run["verification"]["status"] == "passed"
        assert run["domain"] == "catalog" and run["modality"] == "text"
        assert run["usage"]["tools"] == 2
        graph = run["graphs"][0]["nodes"]
        assert graph == [
            {"id": "catalog-left", "parents": []},
            {"id": "catalog-right", "parents": []},
            {"id": "compare-latency", "parents": ["catalog-left", "catalog-right"]},
        ]
        assert (
            client.post("/v1/inference", json={**body, "budget": {"tools": 1}}).json()[
                "status"
            ]
            == "abstained"
        )
        assert (
            client.post(
                "/v1/inference", json={"text": "Compare latency: relay, unknown"}
            ).json()["status"]
            == "abstained"
        )


def test_http_lifecycle_and_redacted_persistence(tmp_path):
    path = tmp_path / "test.sqlite"
    with TestClient(
        create_app(path, "test-key"), headers={"Authorization": "Bearer test-key"}
    ) as client:
        assert client.get("/").status_code == 200
        schema = client.get("/openapi.json").json()
        responses = schema["paths"]["/v1/inference"]["post"]["responses"]
        assert responses["200"]["content"]["application/json"]["schema"][
            "$ref"
        ].endswith("/Execution")
        assert responses["202"]["content"]["application/json"]["schema"][
            "$ref"
        ].endswith("/AcceptedJob")
        assert responses["422"]["content"]["application/json"]["schema"][
            "$ref"
        ].endswith("/ApiError")
        assert client.get("/ready").json()["components"] >= 3
        assert client.get("/v1/components").status_code == 200
        response = client.post(
            "/v1/inference",
            json={"text": "Calculate: 99*17"},
            headers={"Prefer": "respond-async"},
        )
        assert response.status_code == 202
        uri = response.headers["Location"]
        for _ in range(30):
            run = client.get(uri).json()
            if run["status"] != "running":
                break
            time.sleep(0.01)
        assert run["answer"] == "1683"
        revision = client.get(uri + "/graph").json()["graphs"][0]
        rationale = revision["rationale"]
        assert rationale["feasible_candidates"] >= 1
        assert (
            abs(
                revision["utility"]
                - rationale["quality_prior"]
                + sum(
                    rationale[penalty]
                    for penalty in (
                        "latency_penalty",
                        "compute_penalty",
                        "risk_penalty",
                    )
                )
            )
            < 0.001
        )
        assert client.get(uri + "/trace").json()["trace"]
        metrics = client.get("/v1/metrics").json()
        assert (
            metrics["sample"]
            == metrics["accepted"]
            == metrics["verified"]
            == metrics["verification_attempted"]
            == 1
        )

    with sqlite3.connect(path) as db:
        stored = db.execute("SELECT summary FROM executions").fetchone()[0]
        assert "99*17" not in stored and "answer" not in json.loads(stored)
        assert db.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 2

    with TestClient(
        create_app(path, "test-key"), headers={"Authorization": "Bearer test-key"}
    ) as client:
        persisted = client.get(uri).json()
        assert persisted["status"] == "accepted"
        assert "answer" not in persisted


def test_ingestion_and_validation(tmp_path):
    with TestClient(create_app(tmp_path / "test.sqlite", "test-key")) as client:
        assert client.get("/v1/components").status_code == 401
        headers = {"Authorization": "Bearer test-key"}
        assert client.get("/v1/executions/missing", headers=headers).status_code == 404
        assert (
            client.post(
                "/v1/inference",
                json={"text": "missing", "budget": {"units": "5"}},
                headers=headers,
            ).status_code
            == 422
        )


def test_concurrent_http_requests_enforce_capacity_and_recover(tmp_path, monkeypatch):
    from neuroroute import api

    monkeypatch.setattr(api, "MAX_ACTIVE", 2)
    both_started = threading.Event()
    release = asyncio.Event()
    started = 0

    async def provider(facts, dependencies, tokens, timeout):
        nonlocal started
        started += 1
        if started == 2:
            both_started.set()
        await release.wait()
        return Output("answer", facts.text)

    app = create_app(tmp_path / "capacity.sqlite")
    with TestClient(app) as client:
        app.state.engine = Engine(
            {"test": Component("test", (), "answer", provider, 0.95)}
        )
        jobs = [
            client.post(
                "/v1/inference",
                json={"text": text},
                headers={"Prefer": "respond-async"},
            )
            for text in ("first request", "second request")
        ]
        assert [job.status_code for job in jobs] == [202, 202]
        try:
            assert both_started.wait(2)
            overloaded = client.post("/v1/inference", json={"text": "third request"})
            assert overloaded.status_code == 429
            assert overloaded.json() == {"error": "execution_capacity_reached"}
        finally:
            assert client.portal is not None
            client.portal.call(release.set)

        for job, expected in zip(
            jobs, ("first request", "second request"), strict=True
        ):
            deadline = time.monotonic() + 2
            while True:
                run = client.get(job.headers["Location"]).json()
                if run["status"] != "running" or time.monotonic() >= deadline:
                    break
                time.sleep(0.01)
            assert (run["status"], run["answer"]) == ("accepted", expected)
        assert (
            client.post("/v1/inference", json={"text": "retry"}).json()["answer"]
            == "retry"
        )


def test_document_ingestion_and_unsupported_media(tmp_path):
    headers = {"Authorization": "Bearer test-key"}
    with TestClient(create_app(tmp_path / "test.sqlite", "test-key")) as client:
        assert (
            client.post(
                "/v1/documents",
                json={"id": "../invalid", "text": "data"},
                headers=headers,
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/documents", content="x" * 48001, headers=headers
            ).status_code
            == 413
        )
        doc = {
            "id": "test-dataset",
            "text": "Quarterly snacks include chocolate donuts.",
        }
        assert (
            client.post("/v1/documents", json=doc, headers=headers).status_code == 201
        )
        answer = client.post(
            "/v1/inference", json={"text": "Docs: quarterly snacks"}, headers=headers
        ).json()
        assert answer["status"] == "accepted"
        assert answer["sources"] == ["test-dataset#1"]
        assert (
            client.post(
                "/v1/inference",
                json={"text": "Describe the picture", "modality": "image"},
                headers=headers,
            ).json()["status"]
            == "unsupported"
        )
