"""Small-corpus neural retrieval via a local llama.cpp embedding server."""

from __future__ import annotations

import asyncio
import math

from .components import Corpus, Facts, Output
from .local_http import post_json

Vector = tuple[float, ...]
BATCH_SIZE = 16


def normalize(values: list[float]) -> Vector:
    norm = math.hypot(*values)
    if not values or len(values) > 4096 or not math.isfinite(norm) or not norm:
        raise ValueError("invalid_embedding")
    return tuple(value / norm for value in values)


class EmbeddingIndex:
    def __init__(self, corpus: Corpus, port: int, model: str) -> None:
        self.corpus = corpus
        self.port = port
        self.model = model
        self.vectors: dict[tuple[str, str], Vector] = {}
        self.lock = asyncio.Lock()

    async def embed(self, texts: list[str], timeout: float) -> list[Vector]:
        response = await post_json(
            self.port,
            "/v1/embeddings",
            timeout,
            body={"model": self.model, "input": texts, "encoding_format": "float"},
        )
        data = sorted(response["data"], key=lambda item: item["index"])
        if [item["index"] for item in data] != list(range(len(texts))):
            raise ValueError("invalid_embedding_indices")
        return [normalize(item["embedding"]) for item in data]

    async def retrieve(
        self, facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        query = facts.text.strip()
        if query.lower().startswith("docs:"):
            query = query[5:].strip()
        if not query:
            return Output("evidence", "")
        chunks = {
            (f"{key}#{number}", text)
            for key, parts in self.corpus.chunks.items()
            for number, (text, _) in enumerate(parts, 1)
        }
        async with self.lock:
            self.vectors = {
                key: value for key, value in self.vectors.items() if key in chunks
            }
            missing = sorted(chunks.difference(self.vectors))
            for start in range(0, len(missing), BATCH_SIZE):
                group = missing[start : start + BATCH_SIZE]
                vectors = await self.embed(
                    [f"search_document: {text}" for _, text in group], timeout
                )
                self.vectors.update(zip(group, vectors, strict=True))
            (query_vector,) = await self.embed([f"search_query: {query}"], timeout)
            ranked = [
                (
                    sum(a * b for a, b in zip(query_vector, embedding, strict=True)),
                    source,
                    text,
                )
                for (source, text), embedding in self.vectors.items()
            ]
        top = sorted(ranked, reverse=True)[:3]
        if not top:
            return Output("evidence", "")
        # This maps cosine similarity to an evidence-strength heuristic.
        strength = max(0.0, min(1.0, (top[0][0] - 0.45) / 0.55))
        return Output(
            "evidence",
            "\n".join(f"[{source}] {text}" for _, source, text in top),
            tuple(source for _, source, _ in top),
            strength,
        )
