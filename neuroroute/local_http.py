"""JSON transport for explicitly configured loopback model services."""

from __future__ import annotations

import json
from typing import Any

import httpx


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
        async with httpx.AsyncClient(trust_env=False, timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"http://127.0.0.1:{port}{path}",
                json=body,
                files=files,
                data=data,
            ) as response:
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
