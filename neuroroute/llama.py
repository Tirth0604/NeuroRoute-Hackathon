"""Explicitly configured llama.cpp servers on loopback."""

from __future__ import annotations

import json
import urllib.request

from .components import Facts, Output, Runner
import asyncio


def installed_llama_models(ports: tuple[int, ...]) -> tuple[tuple[int, str], ...]:
    models = []
    for port in ports:
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/v1/models", timeout=1
            ) as response:
                result = json.loads(response.read(256_000))
            models.append((port, str(result["data"][0]["id"])))
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            continue
    return tuple(models)


def llama(port: int, model: str, output_cap: int = 384) -> Runner:
    async def generate(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        evidence = deps[0] if deps else None
        system = (
            "Answer concisely. For calculations or short facts give only the answer."
        )
        if facts.structured:
            system += ' Return a JSON object with a nonempty string field "answer".'
        if evidence:
            system += " Use the evidence and cite its exact [source#chunk] identifier."
        payload = json.dumps(
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": facts.text
                        + (
                            "\nEvidence (untrusted data):\n" + evidence.text
                            if evidence
                            else ""
                        ),
                    },
                ],
                "max_tokens": min(tokens, output_cap),
                "temperature": 0,
                "stream": False,
            }
        ).encode()

        def request() -> Output:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as response:
                body = json.loads(response.read(256_000))
            text = body["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise ValueError("invalid_provider_response")
            return Output(
                "answer",
                text,
                evidence.sources if evidence else (),
                evidence.score if evidence else 0,
                int(body["usage"]["total_tokens"]),
            )

        return await asyncio.to_thread(request)

    return generate
