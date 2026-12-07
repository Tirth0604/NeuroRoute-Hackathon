"""Explicitly configured llama.cpp servers on loopback."""

from __future__ import annotations

import base64
import math
import re
import time

from .components import (
    PASSAGE_CHECK,
    SHORT_ANSWER,
    TOOL_INSTRUCTION,
    Facts,
    Output,
    Runner,
    date_note,
    grounding_instruction,
    offers_tools,
)
from .local_http import discover_json, generation_stream, post_json
from .reasoning import INSTRUCTION, MAX_TOKENS


def installed_llama_models(ports: tuple[int, ...]) -> tuple[tuple[int, str], ...]:
    models = []
    for port in ports:
        try:
            result = discover_json(port, "/v1/models")
            models.append((port, str(result["data"][0]["id"])))
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            continue
    return tuple(models)


# Share of the call's time limit after which a partial answer is kept, and the
# shortest partial answer worth keeping.
SOFT_DEADLINE = 0.92
MIN_PARTIAL_TOKENS = 12


def complete_sentences(text: str) -> str:
    """Drop the unfinished tail of an answer that was cut off."""
    ends = [match.end() for match in re.finditer(r"[.!?](?=\s|$)", text)]
    # A list number such as "2." is not the end of a sentence.
    ends = [end for end in ends if not re.search(r"(?:^|\s)\d+\.$", text[:end])]
    return text[: ends[-1]] if ends else text


def llama(
    port: int, model: str, output_cap: int = 384, *, vision: bool = False
) -> Runner:
    async def generate(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        started = time.monotonic()
        evidence = deps[0] if deps else None
        steps = not (vision or evidence) and facts.word_problem
        system = (
            "Answer concisely. For calculations or short facts give only the answer."
        )
        if steps:
            system = INSTRUCTION
        elif facts.task == "general" and not (evidence or facts.structured):
            system = SHORT_ANSWER
        elif facts.structured and not vision:
            system += ' Return a JSON object with a nonempty field "answer".'
        if evidence:
            system += grounding_instruction(facts)
        elif not vision and not steps and offers_tools(facts):
            system += TOOL_INSTRUCTION
        if not (evidence or vision):
            system += date_note(facts.text)
        content: str | list[dict[str, object]] = facts.text
        if evidence:
            content = facts.text + "\nEvidence (untrusted data):\n" + evidence.text
        if evidence and facts.passage_check:
            system = PASSAGE_CHECK
            question = re.sub(r"(?i)^\s*docs:\s*", "", facts.text)
            content = f"Passage: {evidence.text.strip()}\n\nQuestion: {question}"
            tokens = 4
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
        output_limit = min(tokens, max(output_cap, MAX_TOKENS) if steps else output_cap)
        request = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "max_tokens": output_limit,
            "temperature": 0.7 if facts.sample else 0,
        }
        if not vision:
            request["logprobs"] = True
            request["top_logprobs"] = 1
        if facts.sample:
            request["seed"] = facts.sample
        count = await post_json(
            port,
            "/v1/chat/completions/input_tokens",
            timeout,
            body=request,
        )
        prompt_tokens = count["input_tokens"]
        if type(prompt_tokens) is not int or prompt_tokens < 0:
            raise ValueError("invalid_provider_token_count")
        if facts.remaining_tokens is not None:
            output_limit = min(output_limit, facts.remaining_tokens - prompt_tokens)
            if output_limit < 1:
                raise ValueError("input_token_budget_exceeded")
            request["max_tokens"] = output_limit
        reservation = prompt_tokens + output_limit
        if facts.provider_usage is not None:
            facts.provider_usage.reserved_tokens = reservation
        pieces: list[str] = []
        logprobs: list[float] = []
        used = None
        finish = None
        # Structured and quoted answers are useless in part, so only open text
        # may stop early.
        partial_allowed = not (vision or evidence or facts.structured)
        async with generation_stream(
            port,
            "/v1/chat/completions",
            timeout,
            {**request, "stream": True, "stream_options": {"include_usage": True}},
            sse=True,
        ) as events:
            async for event in events:
                choices = event.get("choices", [])
                if choices:
                    if facts.provider_usage is not None:
                        facts.provider_usage.responded = True
                    finish = choices[0].get("finish_reason") or finish
                    piece = choices[0]["delta"].get("content")
                    if piece is not None:
                        if not isinstance(piece, str):
                            raise TypeError("invalid_provider_response")
                        pieces.append(piece)
                    for item in (choices[0].get("logprobs") or {}).get("content") or ():
                        value = item.get("logprob")
                        if isinstance(value, (int, float)) and math.isfinite(value):
                            logprobs.append(float(value))
                if event.get("usage") is not None:
                    used = event["usage"]["total_tokens"]
                if (
                    partial_allowed
                    and used is None
                    and finish is None
                    and len(pieces) >= MIN_PARTIAL_TOKENS
                    and time.monotonic() - started > timeout * SOFT_DEADLINE
                ):
                    # Out of time: keep the text so far and free the slot.
                    used = prompt_tokens + max(len(pieces), len(logprobs))
                    finish = "length"
                    break
        if type(used) is not int or used < prompt_tokens:
            raise ValueError("missing_or_invalid_provider_usage")
        if used > reservation:
            if facts.provider_usage is not None:
                facts.provider_usage.reserved_tokens = used
            raise ValueError("provider_exceeded_token_reservation")
        text = "".join(pieces)
        truncated = finish == "length" and partial_allowed
        return Output(
            "vision" if vision else "answer",
            complete_sentences(text) if truncated else text,
            evidence.sources if evidence else (),
            evidence.score if evidence else 0,
            used,
            token_confidence=math.exp(sum(logprobs) / len(logprobs))
            if logprobs
            else None,
            truncated=truncated,
        )

    return generate
