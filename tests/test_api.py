import asyncio
import json
import sqlite3
import threading
import time

from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.components import Component, Output
from neuroroute.engine import Engine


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
