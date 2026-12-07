import asyncio

from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.components import Component, Corpus, Output, registry
from neuroroute.engine import Engine, quotes_match_sources


def test_grounded_model_replans_when_it_invents_a_quote():
    async def hallucinate(facts, deps, tokens, timeout):
        return Output(
            "answer",
            "[routing#1] Relay never handles interactive requests.",
            deps[0].sources,
            deps[0].score,
        )

    components = registry(Corpus())
    components["hallucinate"] = Component(
        "hallucinate", ("evidence",), "answer", hallucinate, 1.0, family="model"
    )
    # Only the quality profile lets a model write the answer before quoting.
    result = asyncio.run(
        Engine(components).infer("Docs: interactive requests", profile="quality")
    )
    assert result["status"] == "accepted"
    assert (
        result["answer"]
        == "[routing#1] The NeuroRoute handbook states that Relay handles interactive requests."
    )
    assert any(
        event.get("checks") == ["citation_quote_mismatch"] for event in result["trace"]
    )


def test_quotes_must_match_each_named_source():
    sources = (Output("evidence", "[a#1] Red apples.\n[b#1] Green pears."),)
    assert quotes_match_sources("[a#1] Red  apples.\n[b#1] Green pears.", sources)
    assert not quotes_match_sources("[b#1] Red apples.", sources)
    assert not quotes_match_sources(
        "[a#1] Red apples.\nAn unsupported extra claim.", sources
    )


def test_vision_uses_validated_attachment_and_model_budget(tmp_path, monkeypatch):
    from benchmarks.vision_smoke import png

    monkeypatch.setenv("NEUROROUTE_VISION_PORT", "11439")
    monkeypatch.setattr(
        "neuroroute.api.installed_llama_models",
        lambda ports: tuple((port, "test") for port in ports),
    )

    def llama(port, model, output_cap, *, vision):
        assert (port, model, output_cap, vision) == (11439, "test", 96, True)

        async def answer(facts, deps, tokens, timeout):
            assert facts.attachment is not None
            assert facts.attachment.startswith(b"\x89PNG")
            return Output("vision", "Red", tokens=75)

        return answer

    monkeypatch.setattr("neuroroute.api.llama", llama)
    with TestClient(create_app(tmp_path / "vision.sqlite", "")) as client:
        request = {
            "text": "What color?",
            "modality": "vision",
            "attachment_base64": png((255, 0, 0)),
        }
        result = client.post("/v1/inference", json=request).json()
        assert result["answer"] == "Red"
        assert result["usage"]["models"] == 1
        assert result["verification"]["checks"] == [
            "visual_answer_correctness_unverified"
        ]
        inferred = {key: value for key, value in request.items() if key != "modality"}
        result = client.post("/v1/inference", json=inferred).json()
        assert result["answer"] == "Red"
        assert result["modality"] == "vision"
        result = client.post(
            "/v1/inference", json={**request, "budget": {"models": 0}}
        ).json()
        assert result["status"] == "abstained"


def test_vision_transport_sends_png_and_reports_provider_tokens(monkeypatch):
    import base64
    from contextlib import asynccontextmanager
    from dataclasses import replace

    from neuroroute.components import analyze
    from neuroroute.llama import llama

    async def post(port, path, timeout, *, body):
        assert (port, path) == (11439, "/v1/chat/completions/input_tokens")
        assert body["max_tokens"] == 8
        parts = body["messages"][1]["content"]
        assert parts[0] == {"type": "text", "text": "What color?"}
        assert parts[1] == {
            "type": "image_url",
            "image_url": {
                "url": "data:image/png;base64," + base64.b64encode(b"image").decode()
            },
        }
        return {"input_tokens": 72}

    @asynccontextmanager
    async def stream(port, path, timeout, body, *, sse):
        assert (port, path, sse) == (11439, "/v1/chat/completions", True)
        assert body["max_tokens"] == 2

        async def events():
            yield {"choices": [{"delta": {"content": "red"}}]}
            yield {"choices": [], "usage": {"total_tokens": 74}}

        yield events()

    monkeypatch.setattr("neuroroute.llama.post_json", post)
    monkeypatch.setattr("neuroroute.llama.generation_stream", stream)
    facts = replace(analyze("What color?"), attachment=b"image", remaining_tokens=74)
    output = asyncio.run(llama(11439, "test", vision=True)(facts, (), 8, 10))
    assert (output.kind, output.text, output.tokens) == ("vision", "red", 74)
