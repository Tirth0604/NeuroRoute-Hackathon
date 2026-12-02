import json
import sqlite3
import time

from fastapi.testclient import TestClient

from neuroroute.api import create_app


def test_http_lifecycle_and_redacted_persistence(tmp_path):
    path = tmp_path / "test.sqlite"
    with TestClient(
        create_app(path, "test-key"), headers={"Authorization": "Bearer test-key"}
    ) as client:
        assert client.get("/").status_code == 200
        assert client.get("/openapi.json").status_code == 200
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
        assert client.get(uri + "/graph").json()["graphs"]
        assert client.get(uri + "/trace").json()["trace"]
        assert client.get("/v1/metrics").json()["sample"] == 1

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
