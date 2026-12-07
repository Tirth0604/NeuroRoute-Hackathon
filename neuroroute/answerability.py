"""Does a passage answer a document question, or only share words with it?

Matching words is weak evidence: "Who founded Atlas?" shares a name with every
sentence about Atlas. A passage therefore counts as full support only when one
sentence holds every distinctive word of the question, in the same order, with
the same negation and with a new value of the kind asked for.
"""

from __future__ import annotations

import re
from collections.abc import Callable

FULL, PARTIAL, NONE = "full", "partial", "none"
WORD = re.compile(r"(?:[^\W_]|[̀-ͯऀ-෿])+")
SENTENCE = re.compile(r"(?<=[.!?])\s+")
NEGATION = re.compile(
    r"\b(?:no|not|never|none|nothing|nobody|neither|nor|without|cannot|unable)\b|n't\b",
    re.IGNORECASE,
)
QUANTITY = re.compile(
    r"\d|^(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|half|dozen|hundred|thousand|million|billion|once|twice|noon|midnight"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
    r"|january|february|march|april|may|june|july|august|september|october"
    r"|november|december|monthly|weekly|daily|yearly|annually)\b",
    re.IGNORECASE,
)
ASKS_QUANTITY = re.compile(
    r"\bhow (?:many|much|long|old|far|large|big|tall|fast|often)\b|\bwhen\b"
    r"|\b(?:what|which) (?:year|date|century|percent\w*|time|day|month|decade)\b"
    r"|\b(?:costs?|prices?|fees?|salary)\b",
    re.IGNORECASE,
)
# Words that turn a fact around: "fled from Italy" is not "fled to Italy".
DIRECTION = frozenset(["from", "before", "after", "against", "until", "since"])
ASKS_NAME = re.compile(r"\b(?:who|whose|whom|where)\b", re.IGNORECASE)
# "Which tier ..." names the kind of answer, so the passage need not repeat it.
ANSWER_KIND = re.compile(
    r"\bwhich\s+([^\W\d_]+)"
    r"|\bwhat\s+(tier|kind|type|sort|service|component|name|number|time|day|date|year)\b",
    re.IGNORECASE,
)
# "Docs: interactive requests" is a lookup, not a question: it asks for the passage.
IS_QUESTION = re.compile(
    r"\?|\b(?:who|whose|whom|what|which|when|where|why|how|is|are|was|were|do|does|did"
    r"|can|could|will|would|should|has|have|had)\b",
    re.IGNORECASE,
)
# A verified match keeps the question's words together and the value beside them.
MIN_TERMS = 3
MIN_LOOKUP_TERMS = 2
MAX_GAP = 4
NEARBY = 6


def has_answer_kind(question: str, sentence: str) -> bool:
    """The sentence adds a number, date or name when the question wants one."""
    known = {word.lower() for word in WORD.findall(question)}
    new = [
        word.strip("([\"'")
        for word in sentence.split()
        if not {part.lower() for part in WORD.findall(word)} <= known
    ]
    if ASKS_QUANTITY.search(question):
        return any(QUANTITY.search(word) for word in new)
    if ASKS_NAME.search(question) and sentence.isascii():
        return any(word[:1].isupper() for word in new)
    return True


def support(
    question: str, terms: set[str], passages: list[str], stem: Callable[[str], str]
) -> str:
    """Grade ``passages`` for a question whose distinctive stems are ``terms``."""
    asked = [stem(word) for word in WORD.findall(question.lower())]
    kind = {
        stem((match[1] or match[2]).lower()) for match in ANSWER_KIND.finditer(question)
    }
    wanted = [word for word in dict.fromkeys(asked) if word in terms - kind]
    negated = bool(NEGATION.search(question))
    minimum = MIN_TERMS if IS_QUESTION.search(question) else MIN_LOOKUP_TERMS
    best = NONE
    for passage in passages:
        for sentence in SENTENCE.split(passage):
            if not has_answer_kind(question, sentence):
                continue
            best = PARTIAL
            spans = list(WORD.finditer(sentence))
            words = [stem(span[0].lower()) for span in spans]
            if (
                len(wanted) < minimum
                or negated != bool(NEGATION.search(sentence))
                or not DIRECTION & set(asked) <= set(words)
            ):
                continue
            for first in [at for at, word in enumerate(words) if word == wanted[0]]:
                last = first
                for term in wanted[1:]:
                    if term not in words[last + 1 :]:
                        break
                    last = words.index(term, last + 1)
                else:
                    if last - first >= len(wanted) + MAX_GAP:
                        continue
                    start = spans[max(0, first - NEARBY)].start()
                    end = spans[min(len(spans) - 1, last + NEARBY)].end()
                    if has_answer_kind(question, sentence[start:end]):
                        return FULL
    return best


def grade(
    question: str, terms: set[str], passages: list[str], stem: Callable[[str], str]
) -> str:
    """Like ``support``, but each part of a two-part question may use its own passage."""
    whole = support(question, terms, passages, stem)
    parts = re.split(r"\band\b", question, flags=re.IGNORECASE)
    if whole == FULL or len(parts) == 1:
        return whole
    grades = [support(part, terms, passages, stem) for part in parts]
    if set(grades) == {FULL}:
        return FULL
    return NONE if set(grades) == {NONE} else PARTIAL
