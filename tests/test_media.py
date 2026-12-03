import base64
import io
import struct
import wave

import pytest
from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.components import Output
from neuroroute.media import decode_attachment


def png(width=140, height=30):
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        + struct.pack(">II", width, height)
        + b"\x00" * 9
    )


def wav(rate=16000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        writer.writeframes(b"\x00\x00" * 32)
    return buffer.getvalue()


def encoded(payload):
    return base64.b64encode(payload).decode("ascii")


def test_attachment_validation():
    assert decode_attachment("image", encoded(png())) == png()
    assert decode_attachment("audio", encoded(wav())) == wav()
    with pytest.raises(ValueError, match="png_dimensions"):
        decode_attachment("image", encoded(png(5000)))
    with pytest.raises(ValueError, match="wav_format"):
        decode_attachment("audio", encoded(wav(8000)))
    with pytest.raises(ValueError, match="text_attachment_unsupported"):
        decode_attachment("text", encoded(png()))
    with pytest.raises(ValueError, match="png_required"):
        decode_attachment("image", encoded(wav()))


def test_media_routes_through_api_and_preserves_private_attachment(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("NEUROROUTE_OCR_COMMAND", "tesseract")
    monkeypatch.setenv("NEUROROUTE_WHISPER_PORT", "11438")
    monkeypatch.setattr("neuroroute.api.shutil.which", lambda _: "ocr-test")

    async def image(facts, deps, tokens, timeout):
        assert facts.attachment == png()
        return Output("image", "Line one\nLine two")

    async def whisper(port, path, timeout, *, wav):
        assert (port, path) == (11438, "/inference")
        assert wav.startswith(b"RIFF")
        return {"text": "The spoken result."}

    monkeypatch.setattr("neuroroute.media.ocr", lambda _: image)
    monkeypatch.setattr("neuroroute.media.post_json", whisper)

    path = tmp_path / "media.sqlite"
    with TestClient(create_app(path, "")) as client:
        item = {
            "text": "Read the text",
            "modality": "image",
            "attachment_base64": encoded(png()),
        }
        result = client.post("/v1/inference", json=item).json()
        assert result["answer"] == "Line one\nLine two"
        assert result["verification"]["checks"] == [
            "recognition_correctness_unverified"
        ]
        assert encoded(png()) not in str(result)
        assert result["graphs"][0]["nodes"][0]["id"] == "ocr-png"
        inferred = client.post(
            "/v1/inference",
            json={"text": item["text"], "attachment_base64": item["attachment_base64"]},
        ).json()
        assert inferred["task"] == "image" and inferred["answer"] == result["answer"]
        missing = client.post(
            "/v1/inference", json={"text": "OCR: read the label"}
        ).json()
        assert (missing["domain"], missing["modality"], missing["reason"]) == (
            "media",
            "image",
            "attachment_required",
        )
        assert (
            client.post("/v1/inference", json={**item, "modality": "text"}).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/inference", json={**item, "attachment_base64": "garbage"}
            ).status_code
            == 422
        )
        assert (
            client.post("/v1/inference", json={**item, "budget": {"tools": 0}}).json()[
                "status"
            ]
            == "abstained"
        )
        assert (
            client.post(
                "/v1/inference", json={"text": "Read", "modality": "image"}
            ).json()["reason"]
            == "attachment_required"
        )
        sound = client.post(
            "/v1/inference",
            json={
                "text": "Transcribe the WAV",
                "attachment_base64": encoded(wav()),
            },
        ).json()
        assert sound["answer"] == "The spoken result."
        assert sound["task"] == "audio"
        assert sound["usage"]["models"] == 1
        assert {
            row["id"]: row["modalities"] for row in client.get("/v1/components").json()
        }["transcribe-wav"] == ["audio"]

    with TestClient(create_app(path, "")) as client:
        saved = client.get("/v1/executions/" + result["id"]).json()
        assert "answer" not in saved
        assert encoded(png()) not in str(saved)
