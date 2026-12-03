from fastapi.testclient import TestClient

from neuroroute.api import create_app


def test_registry_exposes_contracts_and_observed_history(tmp_path):
    with TestClient(create_app(tmp_path / "registry.sqlite")) as client:
        before = {row["id"]: row for row in client.get("/v1/components").json()}
        calculator = before["calculator"]
        assert calculator["resource_requirements"]["tool_calls"] == 1
        assert (
            calculator["input_schema"]["request"]["properties"]["text"]["type"]
            == "string"
        )
        assert (
            calculator["output_schema"]["$defs"]["Output"]["properties"]["tokens"][
                "type"
            ]
            == "integer"
        )
        assert calculator["reliability_history"] == []
        result = client.post("/v1/inference", json={"text": "Calculate: 6*7"})
        assert result.json()["answer"] == "42"
        after = {row["id"]: row for row in client.get("/v1/components").json()}
        history = after["calculator"]["reliability_history"]
        assert history[0]["task"] == "arithmetic"
        assert history[0]["latency_ms"] >= 0
        assert 0 <= history[0]["operational_success"] <= 1
