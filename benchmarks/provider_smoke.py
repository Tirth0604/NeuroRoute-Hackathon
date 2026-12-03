"""Prove bounded generation and server-side slot release on isolated llama.cpp."""

import argparse
import asyncio
import time
from dataclasses import replace

import httpx

from neuroroute.components import analyze
from neuroroute.llama import installed_llama_models, llama
from neuroroute.local_http import generation_stream


async def validate(port: int) -> None:
    ((_, model),) = installed_llama_models((port,))
    facts = analyze("What is the capital of France?")
    runner = llama(port, model)
    output = await runner(replace(facts, remaining_tokens=100), (), 16, 10)
    assert output.text.strip().lower().strip(".") == "paris" and output.tokens <= 100
    try:
        await runner(replace(facts, remaining_tokens=8), (), 16, 10)
    except ValueError as exc:
        assert str(exc) == "input_token_budget_exceeded"
    else:
        raise AssertionError("generation fit a budget smaller than the prompt")

    async with httpx.AsyncClient(trust_env=False, timeout=3) as client:

        async def busy() -> bool:
            response = await client.get(f"http://127.0.0.1:{port}/slots")
            response.raise_for_status()
            (slot,) = response.json()
            return bool(slot["is_processing"])

        assert not await busy()
        started = asyncio.Event()

        async def generate() -> None:
            async with generation_stream(
                port,
                "/v1/chat/completions",
                10,
                {
                    "model": model,
                    "stream": True,
                    "max_tokens": 600,
                    "ignore_eos": True,
                    "messages": [{"role": "user", "content": "Count upwards slowly."}],
                },
                sse=True,
            ) as events:
                async for _ in events:
                    started.set()

        task = asyncio.create_task(generate())
        try:
            await asyncio.wait_for(started.wait(), 10)
            assert await busy()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        began = time.monotonic()
        while await busy():
            if time.monotonic() - began > 3:
                raise AssertionError(
                    "provider still processing three seconds after cancellation"
                )
            await asyncio.sleep(0.05)
        print(
            f"accepted_tokens={output.tokens} over_budget=refused slot_released_ms={(time.monotonic() - began) * 1000:.1f}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    asyncio.run(validate(parser.parse_args().port))
