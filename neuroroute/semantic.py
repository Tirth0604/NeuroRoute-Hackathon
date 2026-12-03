"""Independent entailment checks for grounded model drafts."""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import Callable
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from threading import Lock

from .components import CITATION, Component, Facts, Output

Prediction = dict[str, float]
Classifier = Callable[[list[tuple[str, str]], int], tuple[list[Prediction], int]]
LABELS = {"entailment", "contradiction", "neutral"}
CONTRADICTION_THRESHOLD = 0.80
SUPPORT_THRESHOLD = 0.85


def load_classifier(path: Path) -> Classifier:
    """Load operator-supplied MiniLM files without downloading code or weights."""
    runtime = import_module("onnxruntime")
    numpy = import_module("numpy")
    tokenizer = import_module("tokenizers").Tokenizer.from_file(
        str(path / "tokenizer.json")
    )
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    options = runtime.SessionOptions()
    options.intra_op_num_threads = 1
    session = runtime.InferenceSession(
        str(path / "model_quint8_avx2.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    inputs = {item.name for item in session.get_inputs()}
    if (
        not {"input_ids", "attention_mask"}
        <= inputs
        <= {"input_ids", "attention_mask", "token_type_ids"}
    ):
        raise ValueError("invalid_nli_inputs")
    config = json.loads((path / "config.json").read_text(encoding="utf-8"))
    labels = [config["id2label"][str(index)].lower() for index in range(3)]
    if set(labels) != LABELS:
        raise ValueError("invalid_nli_labels")
    lock = Lock()

    def predict(
        pairs: list[tuple[str, str]], max_tokens: int
    ) -> tuple[list[Prediction], int]:
        if not 1 <= len(pairs) <= 4:
            raise ValueError("invalid_nli_batch")
        if not lock.acquire(blocking=False):
            raise ValueError("semantic_verifier_busy")
        try:
            encoded = tokenizer.encode_batch(pairs)
            used = sum(len(item.ids) for item in encoded)
            if used > max_tokens or len(encoded[0].ids) > 512:
                raise ValueError("semantic_input_budget_exceeded")
            fields = {
                "input_ids": [item.ids for item in encoded],
                "attention_mask": [item.attention_mask for item in encoded],
                "token_type_ids": [item.type_ids for item in encoded],
            }
            feed = {name: numpy.asarray(fields[name], dtype="int64") for name in inputs}
            logits = session.run(None, feed)[0]
        finally:
            lock.release()
        results: list[Prediction] = []
        for row in logits:
            values = row.tolist()
            if len(values) != 3 or not all(math.isfinite(value) for value in values):
                raise ValueError("invalid_nli_scores")
            highest = max(values)
            weights = [math.exp(value - highest) for value in values]
            total = sum(weights)
            results.append(
                dict(zip(labels, (weight / total for weight in weights), strict=True))
            )
        return results, used

    return predict


def claim_pairs(answer: str, grounding: Output) -> list[tuple[str, str]]:
    evidence = {
        match[1]: line[match.end() :].strip()
        for line in grounding.text.splitlines()
        if (match := CITATION.match(line)) is not None
    }
    lines = answer.strip().splitlines()
    if not 1 <= len(lines) <= 4:
        return []
    pairs = []
    for line in lines:
        stripped = line.strip()
        match = CITATION.match(stripped)
        if match is None or match[1] not in evidence:
            return []
        hypothesis = stripped[match.end() :].strip()
        if not hypothesis or len(hypothesis) > 500 or CITATION.search(hypothesis):
            return []
        pairs.append((evidence[match[1]], hypothesis))
    return pairs


def attach_verifier(components: dict[str, Component], predict: Classifier) -> None:
    def make_draft(component: Component) -> Component:
        async def draft(
            facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
        ) -> Output:
            result = await component.run(
                replace(facts, semantic_grounding=True), deps, tokens, timeout
            )
            return replace(result, kind="draft", grounding=deps[0])

        return replace(component, output="draft", run=draft)

    async def verify(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        draft = deps[0]
        assert draft.grounding is not None
        value = json.loads(draft.text) if facts.structured else {"answer": draft.text}
        if not isinstance(value, dict) or not isinstance(value.get("answer"), str):
            return replace(
                draft,
                kind="answer",
                tokens=0,
                verification_issue="invalid_answer_schema",
            )
        pairs = claim_pairs(value["answer"], draft.grounding)
        if not pairs:
            return replace(
                draft,
                kind="answer",
                tokens=0,
                verification_issue="invalid_semantic_claims",
            )
        predictions, used = await asyncio.to_thread(predict, pairs, tokens)
        if len(predictions) != len(pairs):
            raise ValueError("invalid_nli_batch_output")
        support = min(prediction["entailment"] for prediction in predictions)
        issue = None
        if any(
            prediction["contradiction"] >= CONTRADICTION_THRESHOLD
            for prediction in predictions
        ):
            issue = "semantic_contradiction"
        elif support < SUPPORT_THRESHOLD:
            issue = "semantic_support_insufficient"
        return replace(
            draft,
            kind="answer",
            tokens=used,
            verification_issue=issue,
            semantic_entailment=support,
            semantic_claims=len(pairs),
        )

    targets = [
        item
        for item in components.values()
        if item.family == "model"
        and item.inputs == ("evidence",)
        and item.output == "answer"
    ]
    if targets:
        components.update((item.id, make_draft(item)) for item in targets)
        components["semantic-verifier"] = Component(
            "semantic-verifier",
            ("draft",),
            "answer",
            verify,
            0.97,
            80,
            2,
            "model",
            requirements=("evidence",),
        )
