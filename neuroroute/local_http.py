"""JSON transport for explicitly configured loopback model services."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx


def discover_json(port: int, path: str) -> dict[str, Any]:
    """Discover models without environment proxies or redirects."""
    try:
        with (
            httpx.Client(trust_env=False, timeout=1) as client,
            client.stream("GET", f"http://127.0.0.1:{port}{path}") as response,
        ):
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > 256_000:
                    raise ValueError("provider_discovery_too_large")
    except httpx.HTTPError as exc:
        raise OSError("local_provider_unavailable") from exc
    result = json.loads(content)
    if not isinstance(result, dict):
        raise TypeError("invalid_provider_discovery")
    return result


@asynccontextmanager
async def generation_stream(
    port: int, path: str, timeout: float, body: dict[str, Any], *, sse: bool
) -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
    """Close the provider connection on cancellation or deadline."""
    try:
        async with (
            httpx.AsyncClient(trust_env=False, timeout=timeout) as client,
            client.stream(
                "POST", f"http://127.0.0.1:{port}{path}", json=body
            ) as response,
        ):
            response.raise_for_status()

            async def events() -> AsyncIterator[dict[str, Any]]:
                size = 0
                async for line in response.aiter_lines():
                    size += len(line)
                    if size > 2_000_000:
                        raise ValueError("provider_response_too_large")
                    if sse:
                        if not line.startswith("data:"):
                            continue
                        line = line[5:].strip()
                        if line == "[DONE]":
                            break
                    if line.strip():
                        event = json.loads(line)
                        if not isinstance(event, dict) or "error" in event:
                            raise ValueError("invalid_provider_event")
                        yield event

            yield events()
    except httpx.HTTPError as exc:
        raise OSError("local_provider_unavailable") from exc


async def post_json(
    port: int,
    path: str,
    timeout: float,
    *,
    body: dict[str, Any] | None = None,
    wav: bytes | None = None,
) -> dict[str, Any]:
    files = {"file": ("audio.wav", wav, "audio/wav")} if wav is not None else None
    data = {"response_format": "json", "temperature": "0"} if files else None
    content = bytearray()
    try:
        async with (
            httpx.AsyncClient(trust_env=False, timeout=timeout) as client,
            client.stream(
                "POST",
                f"http://127.0.0.1:{port}{path}",
                json=body,
                files=files,
                data=data,
            ) as response,
        ):
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > 2_000_000:
                    raise ValueError("provider_response_too_large")
    except httpx.HTTPError as exc:
        raise OSError("local_provider_unavailable") from exc
    result = json.loads(content)
    if not isinstance(result, dict):
        raise TypeError("invalid_provider_response")
    return result
