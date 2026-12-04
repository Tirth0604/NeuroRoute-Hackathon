import asyncio
import json
import logging
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.components import Component, Corpus, Output, analyze, registry
from neuroroute.engine import Budget, Engine
from neuroroute.llama import llama
from neuroroute.local_http import generation_stream


def test_prompt_count_refuses_generation_at_limit(monkeypatch):
    async def count(port, path, timeout, *, body):
        assert path.endswith("/input_tokens")
        return {"input_tokens": 64}

    def no_generation(*args, **kwargs):
        pytest.fail("generation called after exhausting the input budget")

    monkeypatch.setattr("neuroroute.llama.post_json", count)
    monkeypatch.setattr("neuroroute.llama.generation_stream", no_generation)
    facts = replace(analyze("Hello"), remaining_tokens=64)
    with pytest.raises(ValueError, match="input_token_budget_exceeded"):
        asyncio.run(llama(11435, "local")(facts, (), 16, 2))


def test_stream_cancellation_closes_provider_connection():
    async def scenario():
        disconnected = asyncio.Event()

        async def provider(reader, writer):
            try:
                headers = await reader.readuntil(b"\r\n\r\n")
                for line in headers.splitlines():
                    name, _, value = line.partition(b":")
                    if name.lower() == b"content-length":
                        await reader.readexactly(int(value))
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                    b'Content-Length: 10000\r\n\r\ndata: {"chunk":1}\n\n'
                )
                await writer.drain()
                assert await reader.read() == b""
                disconnected.set()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(provider, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            started = asyncio.Event()

            async def client():
                async with generation_stream(
                    port, "/generation", 5, {}, sse=True
                ) as events:
                    async for event in events:
                        assert event == {"chunk": 1}
                        started.set()

            task = asyncio.create_task(client())
            try:
                await asyncio.wait_for(started.wait(), 3)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await asyncio.wait_for(disconnected.wait(), 3)

    asyncio.run(scenario())


def test_failed_generation_reservation_prevents_another_model_call():
    async def broken(facts, deps, tokens, timeout):
        facts.provider_usage.reserved_tokens = facts.remaining_tokens
        raise OSError("stream disconnected")

    async def fallback(facts, deps, tokens, timeout):
        pytest.fail("a replacement model cannot spend already reserved tokens")

    engine = Engine(
        {
            "broken": Component("broken", (), "answer", broken, 0.95, family="model"),
            "fallback": Component(
                "fallback", (), "answer", fallback, 0.8, family="model"
            ),
        }
    )
    result = asyncio.run(engine.infer("A text prompt.", budget=Budget(tokens=80)))
    assert result["status"] == "abstained"
    assert result["usage"]["tokens"] == 80
    assert result["usage"]["models"] == 1


def test_unavailable_provider_respects_revision_budget_and_falls_back():
    attempts = []

    async def missing(facts, deps, tokens, timeout):
        attempts.append("missing")
        raise OSError("local_provider_unavailable")

    async def fallback(facts, deps, tokens, timeout):
        attempts.append("fallback")
        return Output("answer", "Known fallback", tokens=4)

    engine = Engine(
        {
            "missing": Component(
                "missing", (), "answer", missing, 0.99, family="model"
            ),
            "fallback": Component(
                "fallback", (), "answer", fallback, 0.81, family="model"
            ),
        }
    )
    result = asyncio.run(engine.infer("Summarize.", budget=Budget(revisions=0)))
    assert result["status"] == "abstained" and attempts == ["missing"]
    attempts.clear()
    result = asyncio.run(engine.infer("Summarize.", budget=Budget(revisions=1)))
    assert result["answer"] == "Known fallback"
    assert attempts == ["missing", "fallback"]


def test_tool_exception_isolated_to_request():
    engine = Engine(registry(Corpus()))
    broken = asyncio.run(engine.infer("Calculate: 3 / 0"))
    assert broken["status"] == "abstained" and broken["answer"] is None
    assert any(
        event.get("component") == "calculator" and event.get("status") == "failed"
        for event in broken["trace"]
    )
    recovered = asyncio.run(engine.infer("Calculate: 3 + 4"))
    assert recovered["answer"] == "7"


@pytest.mark.parametrize(
    ("text", "proposal", "budget", "answer"),
    [
        ("Could you calculate 8 * 7?", '{"need_tool":"calculator"}', Budget(), "56"),
        ("What is the latency of relay?", '{"need_tool":"catalog"}', Budget(), "18 ms"),
        (
            "Could you calculate 8 * 7?",
            '{"need_tool":"calculator"}',
            Budget(tools=0),
            None,
        ),
        (
            "Could you calculate 8 * 7?",
            '{"need_tool":"calculator"}',
            Budget(revisions=0),
            None,
        ),
        (
            "Could you calculate 8 * 7?",
            '{"need_tool":"calculator","argument":"9*9"}',
            Budget(),
            None,
        ),
        ("Write a poem.", '{"need_tool":"shell"}', Budget(), None),
    ],
)
def test_post_generation_tool_escalation(text, proposal, budget, answer, monkeypatch):
    # Keep the request on the model path so the model's tool proposal is tested;
    # learned routing would otherwise call the tool before any model runs.
    monkeypatch.setattr("neuroroute.components.TOOL_THRESHOLD", 1.1)

    async def generate(facts, deps, tokens, timeout):
        return Output("answer", proposal, tokens=8)

    components = registry(Corpus())
    components["generator"] = Component(
        "generator", (), "answer", generate, 0.95, family="model"
    )
    outcome = asyncio.run(Engine(components).infer(text, budget=budget))
    assert outcome["answer"] == answer
    assert outcome["usage"]["tools"] == int(answer is not None)
    assert proposal not in str(outcome)


def test_json_logs_exclude_request_data(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("NEUROROUTE_LOG_FORMAT", "json")
    with (
        caplog.at_level(logging.INFO, logger="neuroroute.api"),
        TestClient(create_app(tmp_path / "log.sqlite", "secret-token")) as client,
    ):
        response = client.post(
            "/v1/inference",
            json={"text": "Calculate: 289 * 199"},
            headers={"Authorization": "Bearer secret-token"},
        )
    event = json.loads(caplog.records[-1].getMessage())
    assert event == {
        "event": "execution_finished",
        "id": response.json()["id"],
        "status": "accepted",
        "reason": "verification_threshold_met",
    }
    assert "secret-token" not in caplog.text and "289" not in caplog.text
