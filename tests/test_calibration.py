import json

import pytest
from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.calibration import Calibration, fit, metrics


def test_calibration_is_monotone_and_scoped(tmp_path):
    classifier = fit(
        "knowledge", [(0.72, True)] * 4 + [(0.82, False)] * 4 + [(0.9, True)] * 4
    )
    assert classifier.predict("knowledge", 0.72) == classifier.predict(
        "knowledge", 0.82
    )
    assert classifier.predict("knowledge", 0.9) == pytest.approx(5 / 6)
    assert classifier.predict("general", 0.9) is None
    assert classifier.predict("knowledge", 0.5) is None
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps({"calibration": classifier.json()}), encoding="utf-8")
    assert Calibration.load(path) == classifier


def test_empty_and_one_label_training_is_rejected():
    with pytest.raises(ValueError, match="both_outcomes"):
        fit("knowledge", [(0.9, True)] * 12)
    with pytest.raises(ValueError, match="evaluation_empty"):
        metrics([])


def test_brier_and_equal_width_calibration_error():
    assert metrics([(0.75, True), (0.75, False)]) == pytest.approx(
        {"brier": 0.3125, "ece": 0.25}
    )


def test_api_annotation_is_opt_in_and_does_not_change_routing(tmp_path, monkeypatch):
    artifact = tmp_path / "mapping.json"
    artifact.write_text(
        json.dumps(
            {"calibration": Calibration("knowledge", 0.0, ((1.0, 0.61),)).json()}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("NEUROROUTE_CALIBRATION_FILE", str(artifact))
    with TestClient(create_app(tmp_path / "annotation.sqlite", "")) as client:
        result = client.post(
            "/v1/inference", json={"text": "Docs: interactive requests"}
        ).json()
        assert result["status"] == "accepted"
        assert result["verification"]["calibrated_probability"] == 0.61
        assert result["verification"]["confidence"] != 0.61
        tool = client.post("/v1/inference", json={"text": "Calculate: 6 * 7"}).json()
        assert "calibrated_probability" not in tool["verification"]


def test_multi_scope_calibration_bundle_and_logistic_bounds(tmp_path):
    lexical = Calibration("knowledge", 0.0, ((1.0, 0.71),))
    semantic = Calibration("semantic_entailment", 0.0, (), "logistic-v1", 2.0, 0.0)
    report = tmp_path / "multi.json"
    report.write_text(json.dumps({"calibrations": [lexical.json(), semantic.json()]}))
    mappings = Calibration.load_many(report)
    assert mappings == {"knowledge": lexical, "semantic_entailment": semantic}
    assert semantic.predict("knowledge", 0.9) is None
    assert semantic.predict("semantic_entailment", 0.5) == 0.5
    assert semantic.predict("semantic_entailment", 5e-324) == 0
    report.write_text(json.dumps({"calibrations": [lexical.json(), lexical.json()]}))
    with pytest.raises(ValueError, match="duplicate_calibration_task"):
        Calibration.load_many(report)
