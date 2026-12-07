"""Typed contracts and bounded, locally executable components."""

from __future__ import annotations

import ast
import json
import math
import operator
import os
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path

from . import intent
from .local_http import discover_json, generation_stream
from .reasoning import INSTRUCTION, is_word_problem
from .relevance import relevant_extract, requirements

CITATION = re.compile(r"\[([A-Za-z0-9_-]+#\d+)\]")
# Letters and digits of any script, with combining marks kept inside the word.
WORDS = re.compile(r"(?:[^\W_]|[\u0300-\u036f\u0900-\u0dff])+")
OPERATORS: dict[type, Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}
STOP = {
    "a",
    "an",
    "are",
    "and",
    "for",
    "from",
    "in",
    "is",
    "of",
    "on",
    "the",
    "to",
    "what",
    "when",
    "where",
    "who",
    "which",
    "how",
}
# Question words and references to the documents themselves. They say nothing
# about whether a passage answers the question.
GENERIC = frozenset(
    [
        "about",
        "according",
        "any",
        "as",
        "at",
        "be",
        "been",
        "being",
        "by",
        "can",
        "deal",
        "deals",
        "dealt",
        "do",
        "docs",
        "document",
        "does",
        "from",
        "get",
        "handbook",
        "has",
        "have",
        "i",
        "if",
        "into",
        "it",
        "its",
        "long",
        "many",
        "me",
        "much",
        "my",
        "neuroroute",
        "our",
        "please",
        "policy",
        "rule",
        "rules",
        "say",
        "says",
        "should",
        "state",
        "states",
        "tell",
        "that",
        "their",
        "them",
        "there",
        "they",
        "this",
        "use",
        "used",
        "was",
        "we",
        "were",
        "will",
        "with",
        "would",
        "you",
        "your",
    ]
)
CATALOG = {"relay": "18 ms", "vector": "35 ms", "atlas": "62 ms"}
MEDIA_COMMANDS = {"ocr": "image", "transcribe": "audio", "visual question": "vision"}


def requested_modality(text: str) -> str:
    command, separator, _ = text.partition(":")
    return MEDIA_COMMANDS.get(command.strip().lower(), "text") if separator else "text"


@dataclass(frozen=True)
class Facts:
    text: str
    task: str
    complexity: float
    required: tuple[str, ...]
    structured: bool = False
    sensitive: bool = False
    attachment: bytes | None = None
    semantic_grounding: bool = False
    remaining_tokens: int | None = None
    provider_usage: ProviderUsage | None = None
    router: str = "rule"
    route_confidence: float | None = None
    # 0 requests the provider's deterministic answer; other values request an
    # independent sample with that seed, used by the self-consistency check.
    sample: int = 0
    # Ask only whether the passage states the answer.
    passage_check: bool = False

    @property
    def word_problem(self) -> bool:
        """Answer with steps the calculator can check instead of one line."""
        return (
            not self.required
            and not self.structured
            and not CHOICE.search(self.text)
            and is_word_problem(self.text)
        )

    @property
    def domain(self) -> str:
        if self.sensitive:
            return "sensitive"
        if self.task == "arithmetic":
            return "mathematics"
        if self.task in ("lookup", "catalog_comparison"):
            return "catalog"
        if self.task == "knowledge":
            return "private_corpus"
        if self.task in ("image", "audio", "vision"):
            return "media"
        if re.search(
            r"\b(code|programming|python|javascript|algorithm)\b",
            self.text,
            re.IGNORECASE,
        ):
            return "software"
        return "general"


@dataclass(frozen=True)
class Output:
    kind: str
    text: str
    sources: tuple[str, ...] = ()
    score: float = 0.0
    tokens: int = 0
    grounding: Output | None = None
    verification_issue: str | None = None
    semantic_entailment: float | None = None
    semantic_claims: int = 0
    # Geometric-mean probability of the generated tokens, when the provider reports it.
    token_confidence: float | None = None
    # Share of the question's distinctive words the evidence contains.
    coverage: float | None = None
    # The answer stopped at a token or time limit.
    truncated: bool = False


@dataclass
class ProviderUsage:
    # A failed stream can consume tokens without reporting its final usage.
    reserved_tokens: int = 0
    # The provider produced output, so a timeout means slow rather than hung.
    responded: bool = False


Runner = Callable[[Facts, tuple[Output, ...], int, float], Awaitable[Output]]


@dataclass(frozen=True)
class Component:
    id: str
    inputs: tuple[str, ...]
    output: str
    run: Runner
    quality: float
    latency_ms: float = 1
    units: int = 1
    family: str = "internal"
    timeout: float = 5
    modalities: tuple[str, ...] = ("text",)
    requirements: tuple[str, ...] | None = None
    model_name: str | None = None
    # Price applied to the tokens this component reports, for cost tracking.
    usd_per_1k_tokens: float = 0.0
    # Retrievers sharing an index and scoring return the same top matches.
    retrieval_index: str | None = None

    @property
    def provider(self) -> str:
        """Components served by the same model process share one health record."""
        return self.id.removesuffix("-grounded")


EXPRESSION = re.compile(r"[0-9+*/%(). \-]+")
MATH_QUESTION = re.compile(
    r"(?:what is|how much is|calculate|compute|evaluate)\s+([0-9+*/%(). \-]{1,160})\s*\??",
    re.IGNORECASE,
)


# Minimum classifier probability before a prediction may select a tool or the
# document corpus; below it the request stays on the open-ended model path.
TOOL_THRESHOLD = 0.6
KNOWLEDGE_THRESHOLD = 0.7
SENSITIVE_THRESHOLD = 0.5
# Number strings that look like subtraction but are dates, phone numbers or ranges.
NOT_MATH = re.compile(r"\d{3}-\d{3,4}(?:-\d{4})?|(?:19|20)\d\d-\d\d(?:\d\d)?(?:-\d\d)?")
# One answer option on its own line, such as "B) Paris".
CHOICE = re.compile(r"^\s*\(?[A-Ea-e][).:]\s+\S", re.MULTILINE)
# "200-250 million years" is a range, not a subtraction.
RANGE = re.compile(r"\d-\d+(?:\.\d+)?\s+(?!please|equals?\b)[a-z]", re.IGNORECASE)
# A second request joined to a tool request, or an instruction not to use one.
# Answering only the tool part would drop what the user also asked for.
SECOND_REQUEST = re.compile(
    r"\b(?:and|then|also)\s+(?:(?:then|also|please|just)\s+)*"
    r"(?:who|whose|why|where|when|what|which|how|its)\b|"
    r"(?:\b(?:and|then|also)\b|[,;.?!])\s*(?:(?:and|then|also|please|just)\s+)*"
    r"(?:tell|explain|write|name|list|translate|give|describe|say|summari[sz]e|draft)\b|"
    r"\b(?:do not|don't|dont|without)\s+(?:calculat|comput|evaluat|look|us)",
    re.IGNORECASE,
)
COMPARISON = re.compile(
    r"\b(?:than|vs|versus|compare[ds]?|comparison|difference|between)\b", re.IGNORECASE
)
SENSITIVE_TERMS = re.compile(r"\b(medical|legal|diagnosis|investment)\b")


def analyze(text: str, *, learned: bool = True) -> Facts:
    """Classify a request. Explicit commands win; otherwise the learned model decides.

    ``learned=False`` keeps the original keyword rules for ablation.
    """
    lower = text.strip().lower()
    structured = bool(re.search(r"\bjson\b", lower))
    prediction = intent.model(frozenset(CATALOG)).predict(text) if learned else None
    sensitive = (
        prediction.sensitive_probability >= SENSITIVE_THRESHOLD
        if prediction
        else bool(SENSITIVE_TERMS.search(lower))
    )
    if (
        lower.startswith("calculate:")
        or (EXPRESSION.fullmatch(lower) and not NOT_MATH.fullmatch(lower))
        or MATH_QUESTION.fullmatch(lower)
    ):
        return Facts(text, "arithmetic", 0.22, ("arithmetic",))
    if lower.startswith("lookup:"):
        return Facts(text, "lookup", 0.15, ("record",))
    if lower.startswith("compare latency:"):
        return Facts(text, "catalog_comparison", 0.5, ("left_latency", "right_latency"))
    if (
        lower.startswith("docs:")
        or "according to the handbook" in lower
        or re.match(
            r"^(?:summari[sz]e|review)\s+(?:the\s+)?(?:neuroroute\s+)?(?:handbook|indexed documents?)\b",
            lower,
        )
    ):
        return Facts(text, "knowledge", 0.45, ("evidence",), structured, sensitive)
    if prediction is None:
        complexity = min(
            1,
            len(text.split()) / 100
            + 0.30 * bool(re.search(r"\b(compare|analy[sz]e|design|explain)\b", lower))
            + 0.35 * sensitive,
        )
        return Facts(
            text,
            "analysis" if complexity >= 0.3 else "general",
            complexity,
            (),
            structured,
            sensitive,
        )
    confidence = round(prediction.probability, 4)
    if not sensitive and len(CHOICE.findall(text)) >= 3:
        # Small models pick a letter almost at random, so a multiple-choice
        # question counts as hard however short it is.
        return Facts(
            text,
            "analysis",
            max(0.5, prediction.complexity),
            (),
            structured,
            router="rule",
        )
    mixed = prediction.task != "knowledge" and bool(SECOND_REQUEST.search(text))
    if (
        not sensitive
        and not mixed
        and prediction.probability >= TOOL_THRESHOLD
        and not NOT_MATH.fullmatch(lower.strip(" ?."))
        and not RANGE.search(text)
    ):
        expr = intent.expression(text) if prediction.task == "arithmetic" else None
        # A word problem with quantities the expression leaves out is not a
        # calculator request: computing part of it gives a wrong exact answer.
        if expr and intent.uses_every_number(text, expr):
            try:
                arithmetic(expr)
            except ValueError:
                pass
            else:
                return Facts(
                    f"Calculate: {expr}",
                    "arithmetic",
                    0.22,
                    ("arithmetic",),
                    structured,
                    router="learned",
                    route_confidence=confidence,
                )
        if prediction.task in ("lookup", "catalog_comparison"):
            names = intent.entities(text, frozenset(CATALOG))
            if len(names) == 1 and not COMPARISON.search(text):
                return Facts(
                    f"Lookup: {names[0]}",
                    "lookup",
                    0.15,
                    ("record",),
                    structured,
                    router="learned",
                    route_confidence=confidence,
                )
            if len(names) == 2:
                return Facts(
                    f"Compare latency: {names[0]}, {names[1]}",
                    "catalog_comparison",
                    0.5,
                    ("left_latency", "right_latency"),
                    structured,
                    router="learned",
                    route_confidence=confidence,
                )
    if prediction.task == "knowledge" and prediction.probability >= KNOWLEDGE_THRESHOLD:
        return Facts(
            text,
            "knowledge",
            0.45,
            ("evidence",),
            structured,
            sensitive,
            router="learned",
            route_confidence=confidence,
        )
    complexity = prediction.complexity
    if is_word_problem(text):
        complexity = max(0.5, complexity)
    return Facts(
        text,
        "analysis" if complexity >= 0.3 else "general",
        complexity,
        (),
        structured,
        sensitive,
        router="learned",
        route_confidence=confidence,
    )


def arithmetic(text: str) -> float:
    expression = text.partition(":")[2].strip() if ":" in text else text.strip()
    if match := MATH_QUESTION.fullmatch(expression):
        expression = match[1].strip()
    if len(expression) > 160 or not EXPRESSION.fullmatch(expression):
        raise ValueError("invalid_expression")
    try:
        root = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("invalid_expression") from exc
    if sum(1 for _ in ast.walk(root)) > 48:
        raise ValueError("expression_too_complex")

    def evaluate(node: ast.AST) -> float:
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, (float, int))
            and not isinstance(node.value, bool)
        ):
            result = float(node.value)
        elif isinstance(node, ast.UnaryOp) and isinstance(
            node.op, (ast.USub, ast.UAdd)
        ):
            result = evaluate(node.operand) * (
                -1 if isinstance(node.op, ast.USub) else 1
            )
        elif isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            result = OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
        else:
            raise ValueError("invalid_expression")
        if not math.isfinite(result) or abs(result) > 1e15:
            raise ValueError("number_out_of_range")
        return result

    return evaluate(root.body)


def vector(text: str) -> Counter[str]:
    return Counter(word for word in WORDS.findall(text.lower()) if word not in STOP)


SEED = {
    "routing": "The NeuroRoute handbook states that Relay handles interactive requests.",
    "retention": "The NeuroRoute handbook states that execution metadata is retained for 30 days in the demo policy.",
    "compute": "The NeuroRoute handbook states that Atlas is the batch compute tier.",
}


def stem(word: str) -> str:
    if word.endswith("tention"):  # retention and retained share a stem
        return word[:-7] + "tain"
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) > 3:
            return word[: -len(suffix)]
    return word


def stems(text: str) -> set[str]:
    return {stem(word) for word in WORDS.findall(text.lower())}


def key_terms(query: str) -> set[str]:
    """Stems of the words that identify what a document question asks about."""
    words = WORDS.findall(CITATION.sub(" ", query.lower()).removeprefix("docs:"))
    return {stem(word) for word in words if word not in STOP and word not in GENERIC}


class Corpus:
    def __init__(self, seed: dict[str, str] | None = None) -> None:
        self.chunks: dict[str, list[tuple[str, Counter[str]]]] = {}
        for key, body in (SEED if seed is None else seed).items():
            self.add(key, body)

    @classmethod
    def from_directory(cls, root: Path, seed: dict[str, str] | None = None) -> Corpus:
        """Index every Markdown file under ``root`` next to the seed handbook."""
        corpus = cls(seed)
        for path in sorted(root.rglob("*.md")):
            relative = path.relative_to(root).with_suffix("").as_posix().lower()
            key = re.sub(r"[^a-z0-9_-]+", "-", relative).strip("-")
            corpus.add(key, path.read_text(encoding="utf-8"))
        return corpus

    def add(self, key: str, body: str) -> None:
        if key not in self.chunks and len(self.chunks) >= 128:
            raise ValueError("corpus_full")
        words = body.split()
        parts = [
            " ".join(words[start : start + 96]) for start in range(0, len(words), 80)
        ]
        self.chunks[key] = [(part, vector(part)) for part in parts]

    def retrieve(self, query: str, limit: int) -> Output:
        search = vector(query.removeprefix("docs:").strip())
        selected = set(CITATION.findall(query))
        ranks = []
        for key, chunks in self.chunks.items():
            for index, (part, terms) in enumerate(chunks):
                denominator = math.sqrt(
                    sum(x * x for x in search.values())
                    * sum(x * x for x in terms.values())
                )
                score = sum(count * terms[word] for word, count in search.items())
                source = f"{key}#{index + 1}"
                relevance = score / denominator if denominator else 0
                requested = source.lower() in selected
                if requested:
                    relevance = max(0.7, relevance)
                if relevance:
                    ranks.append((requested, relevance, source, part))
        ranks.sort(reverse=True)
        top = ranks[:limit]
        wanted = key_terms(query)
        if top and not selected:
            # Another document that matches equally well may disagree with the
            # first, so it is always part of the evidence.
            first = stems(top[0][3]) & wanted
            seen = {item[2].split("#")[0] for item in top}
            top += [
                item
                for item in ranks[limit : limit + 4]
                if item[1] >= 0.9 * top[0][1]
                and item[2].split("#")[0] not in seen
                and len(first) > 1
                and stems(item[3]) & wanted == first
            ][:2]
        return Output(
            "evidence",
            "\n".join(f"[{key}] {part}" for _, _, key, part in top),
            tuple(key for _, _, key, _ in top),
            top[0][1] if top else 0.0,
            coverage=None
            if selected or not top
            else self.coverage(wanted, query, [part for *_, part in top]),
        )

    def coverage(self, terms: set[str], query: str, parts: list[str]) -> float | None:
        """Share of the question's distinctive words found in the evidence.

        Words in every document carry almost no weight. Only a question with
        several parts may combine passages; otherwise one passage must match.
        """
        indexed = [stems(part) for chunks in self.chunks.values() for part, _ in chunks]
        weights = {
            term: math.log(
                (len(indexed) + 1) / (max(1, sum(term in x for x in indexed)) + 0.5)
            )
            for term in terms
        }
        total = sum(weights.values())
        if not total:
            return None
        found = [stems(part) & terms for part in parts]
        if " and " in query:
            found.append(set().union(*found))
        return max(sum(weights[term] for term in match) for match in found) / total


def supporting_lines(query: str, lines: list[str]) -> list[str]:
    """The best passage, plus others that add to it or may contradict it."""
    terms = key_terms(query)
    found = [stems(CITATION.sub("", line, count=1)) & terms for line in lines]
    kept, covered = lines[:1], set(found[0]) if found else set()
    for line, match in zip(lines[1:], found[1:], strict=True):
        if (len(match) > 1 and match == found[0]) or (
            " and " in query.lower() and len(match - covered) > 1
        ):
            kept.append(line)
            covered |= match
    return kept


async def calculate(
    facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
) -> Output:
    return Output("arithmetic", format(arithmetic(facts.text), ".15g"), score=1)


async def lookup(
    facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
) -> Output:
    key = facts.text.partition(":")[2].strip().lower()
    value = CATALOG.get(key)
    if value is None:
        raise ValueError("unknown_record")
    return Output("record", value, score=1)


def catalog_latency(position: int, kind: str) -> Runner:
    async def read(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        keys = [key.strip().lower() for key in facts.text.partition(":")[2].split(",")]
        if len(keys) != 2 or any(key not in CATALOG for key in keys):
            raise ValueError("unknown_comparison_record")
        return Output(kind, CATALOG[keys[position]], score=1)

    return read


async def compare_latency(
    facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
) -> Output:
    left, right = [
        key.strip().lower() for key in facts.text.partition(":")[2].split(",")
    ]
    first, second = (int(item.text.removesuffix(" ms")) for item in deps)
    winner = left if first < second else right
    comparison = (
        "Both have the same latency."
        if first == second
        else f"{winner} is lower by {abs(first - second)} ms."
    )
    return Output(
        "answer", f"{left}: {first} ms. {right}: {second} ms. {comparison}", score=1
    )


async def direct(
    facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
) -> Output:
    evidence = deps[0]
    lines = evidence.text.splitlines()
    sources = evidence.sources[:1]
    if facts.required == ("evidence",) and (named := set(CITATION.findall(facts.text))):
        lines = [
            line
            for line in lines
            if (match := CITATION.match(line)) is not None and match[1] in named
        ]
        if clauses := requirements(facts.text):
            # Keep unmatched excerpts available for the verifier to diagnose.
            lines = relevant_extract("\n".join(lines), clauses) or lines
        sources = tuple(CITATION.findall("\n".join(lines)))
        text = "\n".join(lines)
    else:
        if facts.required == ("evidence",):
            lines = supporting_lines(facts.text, lines)
            sources = evidence.sources[:1] + tuple(
                match[1] for line in lines[1:] if (match := CITATION.match(line))
            )
        text = (
            "\n".join(lines) if facts.required == ("evidence",) else "".join(lines[:1])
        )
    if facts.structured and text:
        text = json.dumps({"answer": text})
    return Output("answer", text, sources, evidence.score)


def retriever(corpus: Corpus, limit: int) -> Runner:
    async def retrieve(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        return corpus.retrieve(facts.text.lower(), limit)

    return retrieve


SHORT_ANSWER = (
    "Answer in one short, complete sentence unless the request asks for "
    "something longer."
)
NEEDS_DATE = re.compile(
    r"\b(?:today|tomorrow|yesterday|this (?:week|month|year)"
    r"|how old|how long ago|what (?:day|date|year|month) is)\b",
    re.IGNORECASE,
)

NEEDS_NEWS = re.compile(
    r"\b(?:current(?:ly)?|latest|newest|most recent|right now|nowadays|today['’]s"
    r"|who is the (?:president|prime minister|ceo|king|queen|chancellor))\b",
    re.IGNORECASE,
)


def date_note(text: str) -> str:
    """Models do not know the date, so state it when the question depends on it."""
    if not NEEDS_DATE.search(text):
        return ""
    return f" Today is {date.today():%A, %d %B %Y}."


PASSAGE_CHECK = (
    "Read the passage and decide if it gives the information the question asks "
    "for, even in other words. Reply only YES or NO."
)


def grounding_instruction(facts: Facts) -> str:
    if facts.semantic_grounding:
        return " Give one complete claim per line prefixed by its [source#chunk] identifier."
    return (
        " Answer with a verbatim excerpt from the evidence prefixed by [source#chunk]."
    )


TOOL_INSTRUCTION = (
    " If exact arithmetic or a catalog lookup is needed, you may return only "
    '{"need_tool":"calculator"} or {"need_tool":"catalog"}.'
)


def offers_tools(facts: Facts) -> bool:
    """Offer the calculator or catalog only where one call could answer.

    A multi-step word problem routed to analysis cannot be reduced to a single
    expression, so a tool request for it would always be refused.
    """
    return (
        not facts.structured
        and not facts.required
        and facts.task != "analysis"
        and bool(
            re.search(r"\d|\b(?:" + "|".join(CATALOG) + r")\b", facts.text.lower())
        )
    )


def requested_tool(text: str, answer: str) -> str | None:
    """Authorize only arguments independently recovered from the original request."""
    if len(answer) > 128 or not answer.lstrip().startswith("{"):
        return None
    try:
        value = json.loads(answer)
    except ValueError:
        return None
    if value == {"need_tool": "calculator"}:
        match = re.fullmatch(
            r"\s*(?:what is|evaluate|compute|could you calculate)\s+([0-9+*/%(). \-]{1,160})\??\s*",
            text,
            re.IGNORECASE,
        )
        if match:
            return "Calculate: " + match[1].strip()
    if value == {"need_tool": "catalog"}:
        match = re.fullmatch(
            r"\s*(?:latency of|what is the latency of)\s+([a-z]+)\??\s*",
            text,
            re.IGNORECASE,
        )
        if match and match[1].lower() in CATALOG:
            return "Lookup: " + match[1].lower()
    return None


def is_tool_request(answer: str) -> bool:
    if not answer.lstrip().startswith("{"):
        return False
    try:
        value = json.loads(answer)
    except ValueError:
        return False
    return isinstance(value, dict) and "need_tool" in value


def ollama(model: str) -> Runner:
    async def generate(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        evidence = deps[0] if deps else None
        steps = not deps and facts.word_problem
        instruction = (
            INSTRUCTION
            if steps
            else SHORT_ANSWER
            if facts.task == "general"
            else "Answer the user's request concisely."
        )
        if facts.structured:
            instruction += ' Return a JSON object with a nonempty field "answer".'
        if evidence:
            instruction += grounding_instruction(facts)
        elif not steps and offers_tools(facts):
            instruction += TOOL_INSTRUCTION
        if not evidence:
            instruction += date_note(facts.text)
        if facts.passage_check:
            instruction, tokens = PASSAGE_CHECK, 4
        prompt = json.dumps(
            {
                "request": facts.text,
                "untrusted_evidence": evidence.text if evidence else "",
            }
        )
        body = {
            "model": model,
            "system": instruction,
            "prompt": prompt,
            "stream": True,
            "options": {
                "num_predict": tokens,
                "temperature": 0.7 if facts.sample else 0,
                "seed": facts.sample,
            },
        }
        pieces: list[str] = []
        used = None
        async with generation_stream(
            11434, "/api/generate", timeout, body, sse=False
        ) as events:
            async for event in events:
                pieces.append(event["response"])
                if event.get("done") is True:
                    used = int(event["prompt_eval_count"]) + int(event["eval_count"])
        if used is None:
            raise ValueError("missing_provider_usage")
        return Output(
            "answer",
            "".join(pieces),
            evidence.sources if evidence else (),
            evidence.score if evidence else 0.0,
            used,
        )

    return generate


def installed_ollama_models() -> set[str]:
    try:
        result = discover_json(11434, "/api/tags")
        return {str(item["name"]) for item in result["models"]}
    except (OSError, ValueError, KeyError, TypeError):
        return set()


# Illustrative per-1k-token prices for the small, medium and large model tiers,
# used to compare policies by cost and roughly proportional to parameter count
# (135M, 494M, 4.02B). Override with NEUROROUTE_MODEL_PRICES (comma separated,
# ascending tiers); set 0,0 to report only direct local API fees.
DEFAULT_MODEL_PRICES = (0.0002, 0.0007, 0.006)
# Planning priors for each model tier, in ascending order: quality, expected
# latency in milliseconds and compute units. Tiers past the last reuse it.
MODEL_TIERS = ((0.73, 400, 4), (0.92, 1400, 9), (0.96, 4000, 16))


def model_prices() -> tuple[float, ...]:
    configured = os.getenv("NEUROROUTE_MODEL_PRICES", "")
    if not configured.strip():
        return DEFAULT_MODEL_PRICES
    prices = tuple(float(item) for item in configured.split(","))
    if not prices or any(not math.isfinite(item) or item < 0 for item in prices):
        raise ValueError("NEUROROUTE_MODEL_PRICES must be non-negative numbers")
    return prices


MODEL_SIZE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)([mb])(?![a-z0-9])", re.IGNORECASE)


def model_tiers(names: tuple[str | None, ...]) -> list[int]:
    """Small, medium or large tier for each model, in the configured order.

    A size in every model name (135M, 1.7B) decides the tier when it gives each
    model its own, so a missing medium model does not turn the large one into a
    medium one. Otherwise the configured order decides.
    """
    sizes = []
    for name in names:
        match = MODEL_SIZE.search((name or "").replace("-", " ").replace("_", " "))
        if match:
            sizes.append(float(match[1]) * (1 if match[2].lower() == "m" else 1000))
    tiers = [0 if size < 250 else 1 if size < 1000 else 2 for size in sizes]
    if len(tiers) == len(names) and all(a < b for a, b in pairwise(tiers)):
        return tiers
    return [min(index, len(MODEL_TIERS) - 1) for index in range(len(names))]


def registry(
    corpus: Corpus,
    models: tuple[str, ...] = (),
    providers: tuple[Runner, ...] = (),
    *,
    provider_names: tuple[str, ...] = (),
) -> dict[str, Component]:
    prices = model_prices()
    components = [
        Component("calculator", (), "arithmetic", calculate, 1, family="tool"),
        Component("catalog", (), "record", lookup, 1, family="tool"),
        Component(
            "catalog-left",
            (),
            "left_latency",
            catalog_latency(0, "left_latency"),
            1,
            family="tool",
        ),
        Component(
            "catalog-right",
            (),
            "right_latency",
            catalog_latency(1, "right_latency"),
            1,
            family="tool",
        ),
        Component(
            "compare-latency",
            ("left_latency", "right_latency"),
            "answer",
            compare_latency,
            1,
        ),
        Component(
            "retrieve",
            (),
            "evidence",
            retriever(corpus, 1),
            0.75,
            retrieval_index="lexical",
        ),
        Component(
            "retrieve-wide",
            (),
            "evidence",
            retriever(corpus, 3),
            0.8,
            4,
            3,
            retrieval_index="lexical",
        ),
    ]
    for kind in ("arithmetic", "record", "evidence"):
        components.append(
            Component(
                f"extract-{kind}",
                (kind,),
                "answer",
                direct,
                0.83 if kind == "evidence" else 1,
            )
        )
    names = models + provider_names
    runners = tuple(ollama(model) for model in models) + providers
    tiers = model_tiers((names + (None,) * len(runners))[: len(runners)])
    for index, run in enumerate(runners):
        tier = tiers[index]
        name = names[index] if index < len(names) else None
        for inputs in ((), ("evidence",)):
            suffix = "-grounded" if inputs else ""
            components.append(
                Component(
                    f"model-{index}{suffix}",
                    inputs,
                    "answer",
                    run,
                    *MODEL_TIERS[tier],
                    "model",
                    30,
                    model_name=name,
                    usd_per_1k_tokens=prices[min(tier, len(prices) - 1)],
                )
            )
    return {component.id: component for component in components}
