"""Conservative relevance checks for explicitly sourced time and count questions."""

from __future__ import annotations

import re

SOURCE = re.compile(r"\[[A-Za-z0-9_-]+#[0-9]+\]")
QUESTION = re.compile(r"\b(what time|when|how many)\b([^?]+)\?", re.IGNORECASE)
TIME = re.compile(
    r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b|\b\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?)\b"
    r"|\b(?:noon|midnight|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
    re.IGNORECASE,
)
COUNT = re.compile(
    r"\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b",
    re.IGNORECASE,
)
WORDS = re.compile(r"[a-z]+")
FILLER = {
    "a",
    "an",
    "and",
    "are",
    "at",
    "be",
    "by",
    "did",
    "do",
    "does",
    "for",
    "from",
    "in",
    "is",
    "of",
    "on",
    "please",
    "source",
    "the",
    "to",
    "use",
    "was",
    "were",
    "will",
}
Clause = tuple[str, frozenset[str], frozenset[str]]


def terms(text: str) -> frozenset[str]:
    return frozenset(
        word.removesuffix("s") if len(word) > 3 else word
        for word in WORDS.findall(text.lower())
        if word not in FILLER
    )


def requirements(prompt: str) -> tuple[Clause, ...]:
    named = frozenset(SOURCE.findall(prompt))
    if not named:
        return ()
    return tuple(
        (
            "count" if question[1].lower() == "how many" else "time",
            terms(SOURCE.sub("", question[2])),
            frozenset(SOURCE.findall(question[2])) or named,
        )
        for question in QUESTION.finditer(prompt)
    )


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)


def supports(sentence: str, clause: Clause, source: str) -> bool:
    kind, keywords, named = clause
    # A clock time alone should not satisfy a count question.
    value = (
        TIME.search(sentence)
        if kind == "time"
        else COUNT.search(TIME.sub("", sentence))
    )
    return (
        source in named
        and bool(keywords)
        and keywords <= terms(sentence)
        and bool(value)
    )


def relevant_answer(answer: str, clauses: tuple[Clause, ...]) -> bool:
    excerpts: list[tuple[str, str]] = []
    for line in answer.splitlines():
        if match := SOURCE.match(line.strip()):
            excerpts.extend(
                (match[0], sentence)
                for sentence in sentences(line.strip()[match.end() :].strip())
            )
    return all(
        any(supports(sentence, clause, source) for source, sentence in excerpts)
        for clause in clauses
    )


def relevant_extract(evidence: str, clauses: tuple[Clause, ...]) -> list[str]:
    excerpts = []
    for line in evidence.splitlines():
        if match := SOURCE.match(line):
            matching = [
                sentence
                for sentence in sentences(line[match.end() :].strip())
                if any(supports(sentence, clause, match[0]) for clause in clauses)
            ]
            if matching:
                excerpts.append(f"{match[0]} {' '.join(matching)}")
    return excerpts
