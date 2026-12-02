import asyncio

from neuroroute.components import Component, Corpus, registry
from neuroroute.embeddings import EmbeddingIndex
from neuroroute.engine import Engine


def test_neural_retrieval_caches_and_invalidates_document_vectors(monkeypatch):
    calls = []

    async def embed(port, path, timeout, *, body):
        assert port == 11437
        assert path == "/v1/embeddings"
        inputs = body["input"]
        calls.append(inputs)
        return {
            "data": [
                {
                    "index": index,
                    "embedding": [1, 0]
                    if "Relay" in text or "conversational" in text
                    else [0, 1],
                }
                for index, text in reversed(list(enumerate(inputs)))
            ]
        }

    monkeypatch.setattr("neuroroute.embeddings.post_json", embed)

    async def scenario():
        corpus = Corpus()
        index = EmbeddingIndex(corpus, 11437, "nomic")
        components = registry(corpus)
        components["retrieve-neural"] = Component(
            "retrieve-neural", (), "evidence", index.retrieve, 0.99, units=4
        )
        engine = Engine(components)
        query = "Docs: conversational traffic"
        first = await engine.infer(query)
        assert first["status"] == "accepted"
        assert first["sources"] == ("routing#1",)
        assert any(
            node["component"] == "retrieve-neural"
            for node in first["trace"]
            if node["event"] == "node"
        )
        await engine.infer(query)
        corpus.add("routing", "Relay also receives support requests.")
        await engine.infer(query)
        assert [len(call) for call in calls] == [3, 1, 1, 1, 1]
        assert any("receives support" in text for text in calls[-2])

    asyncio.run(scenario())


def test_neural_provider_failure_preserves_lexical_answer(monkeypatch):
    async def unavailable(*args, **kwargs):
        raise OSError("local_provider_unavailable")

    monkeypatch.setattr("neuroroute.embeddings.post_json", unavailable)

    async def scenario():
        corpus = Corpus()
        index = EmbeddingIndex(corpus, 11437, "nomic")
        components = registry(corpus)
        components["retrieve-neural"] = Component(
            "retrieve-neural", (), "evidence", index.retrieve, 1
        )
        result = await Engine(components).infer("Docs: interactive requests")
        assert result["status"] == "accepted"
        assert result["sources"] == ("routing#1",)
        assert any(event.get("status") == "failed" for event in result["trace"])

    asyncio.run(scenario())
