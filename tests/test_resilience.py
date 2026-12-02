import asyncio

from neuroroute.components import Component, Corpus, Output, registry
from neuroroute.engine import Budget, Engine


def test_cancelled_graph_cancels_in_flight_component():
    async def scenario():
        started = asyncio.Event()
        stopped = asyncio.Event()
        events = []

        async def slow(*args):
            started.set()
            try:
                await asyncio.sleep(9999)
            finally:
                stopped.set()

        engine = Engine({"slow": Component("slow", (), "answer", slow, 1)})
        task = asyncio.create_task(engine.infer("sample", emit=events.append))
        await started.wait()
        task.cancel()
        result = await asyncio.gather(task, return_exceptions=True)
        assert isinstance(result[0], asyncio.CancelledError)
        assert stopped.is_set()
        assert events[-1]["status"] == "cancelled"

    asyncio.run(scenario())


def test_feedback_changes_subsequent_route():
    async def answer(*args):
        return Output("answer", "sample")

    components = {
        "first": Component("first", (), "answer", answer, 0.91),
        "second": Component("second", (), "answer", answer, 0.89),
    }
    engine = Engine(components)
    initial = asyncio.run(engine.infer("sample"))
    engine.history[("general", "first")] = (2000, 0.5)
    updated = asyncio.run(engine.infer("sample"))
    assert initial["graphs"][0]["nodes"][0]["id"] == "first"
    assert updated["graphs"][0]["nodes"][0]["id"] == "second"


def test_provider_output_cannot_bypass_token_limit():
    async def answer(*args):
        return Output("answer", "sample", tokens=75)

    engine = Engine(
        {"model": Component("model", (), "answer", answer, 0.9, family="model")}
    )
    result = asyncio.run(engine.infer("sample", budget=Budget(tokens=70)))
    assert result["status"] == "abstained"
    assert result["usage"]["tokens"] == 75


def test_replanning_reuses_identical_dependencies():
    async def invalid(*args):
        return Output("answer", "bad unstructured answer")

    async def valid(facts, outputs, tokens, timeout):
        return Output(
            "answer",
            '{"answer": "[routing#1] Relay"}',
            outputs[0].sources,
            outputs[0].score,
        )

    components = registry(Corpus())
    del components["extract-evidence"]
    del components["retrieve-wide"]
    components["invalid"] = Component("invalid", ("evidence",), "answer", invalid, 0.98)
    components["valid"] = Component("valid", ("evidence",), "answer", valid, 0.9)
    result = asyncio.run(
        Engine(components).infer("docs: JSON answer for interactive requests")
    )
    assert result["status"] == "accepted"
    assert any(event.get("status") == "reused" for event in result["trace"])
    assert len(result["graphs"]) == 2
