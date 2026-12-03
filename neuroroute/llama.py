"""Explicitly configured llama.cpp servers on loopback."""

from __future__ import annotations

import base64
import json
import urllib.request

from .components import Facts, Output, Runner
from .local_http import post_json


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


def llama(
    port: int, model: str, output_cap: int = 384, *, vision: bool = False
) -> Runner:
    async def generate(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        evidence = deps[0] if deps else None
        system = (
            "Answer concisely. For calculations or short facts give only the answer."
        )
        if facts.structured and not vision:
            system += ' Return a JSON object with a nonempty string field "answer".'
        if evidence:
            system += " Answer with a verbatim excerpt from the evidence prefixed by [source#chunk]."
        content: str | list[dict[str, object]] = facts.text
        if evidence:
            content = facts.text + "\nEvidence (untrusted data):\n" + evidence.text
        if vision:
            if facts.attachment is None:
                raise ValueError("attachment_required")
            image = base64.b64encode(facts.attachment).decode("ascii")
            content = [
                {"type": "text", "text": facts.text},
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64," + image},
                },
            ]
        body = await post_json(
            port,
            "/v1/chat/completions",
            timeout,
            body={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
                "max_tokens": min(tokens, output_cap),
                "temperature": 0,
                "stream": False,
            },
        )
        text = body["choices"][0]["message"]["content"]
        if not isinstance(text, str):
            raise TypeError("invalid_provider_response")
        return Output(
            "vision" if vision else "answer",
            text,
            evidence.sources if evidence else (),
            evidence.score if evidence else 0,
            int(body["usage"]["total_tokens"]),
        )

    return generate
