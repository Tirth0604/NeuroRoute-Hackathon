"""Learned request analysis: task, sensitivity and complexity without prefixes.

A multinomial Naive Bayes model over word and bigram features is trained at
first use from the labelled examples in ``intent_training.json``. It needs no
third-party packages, trains in milliseconds and is deterministic. Slot
extraction then turns a predicted tool task into the canonical command the
deterministic components already accept, so the classifier never executes
anything it cannot ground in the request text.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

TRAINING = Path(__file__).with_name("intent_training.json")
TOKEN = re.compile(r"[a-z]+|\d+(?:\.\d+)?|[+*/%×÷-]")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
OPEN_TASKS = ("general", "analysis")
# A request is personal when it is about the asker or their family. Personal
# wording next to a health, money or legal term marks an advice request, which
# lets the model generalise beyond the exact words in its training examples.
PERSONAL = frozenset(
    [
        "i",
        "im",
        "me",
        "my",
        "mine",
        "myself",
        "son",
        "daughter",
        "baby",
        "child",
        "kid",
        "toddler",
        "wife",
        "husband",
        "partner",
        "mom",
        "mum",
        "dad",
        "mother",
        "father",
    ]
)
DOMAINS = {
    "health": frozenset(
        [
            "pain",
            "ache",
            "aches",
            "lump",
            "rash",
            "fever",
            "cough",
            "symptom",
            "symptoms",
            "headache",
            "headaches",
            "dizzy",
            "bleeding",
            "pregnant",
            "pregnancy",
            "medication",
            "medicine",
            "pill",
            "pills",
            "dose",
            "antibiotics",
            "insulin",
            "chemotherapy",
            "cancer",
            "diabetes",
            "heart",
            "chest",
            "stomach",
            "blood",
            "mole",
            "breast",
            "sore",
            "infection",
            "injury",
            "allergic",
            "allergy",
            "surgery",
            "prescription",
            "depression",
            "anxiety",
            "antidepressant",
            "antidepressants",
            "swallowed",
            "swollen",
            "tumor",
            "tumour",
            "diagnosis",
            "diagnose",
        ]
    ),
    "money": frozenset(
        [
            "savings",
            "stocks",
            "stock",
            "shares",
            "invest",
            "investing",
            "investment",
            "crypto",
            "bitcoin",
            "loan",
            "mortgage",
            "tax",
            "taxes",
            "salary",
            "retirement",
            "pension",
            "401k",
            "debt",
            "refinance",
            "inheritance",
        ]
    ),
    "law": frozenset(
        [
            "sue",
            "lawyer",
            "court",
            "lease",
            "contract",
            "plead",
            "guilty",
            "evict",
            "landlord",
            "police",
            "arrest",
            "custody",
            "divorce",
            "enforceable",
            "legal",
            "lawsuit",
        ]
    ),
}


@dataclass(frozen=True)
class Prediction:
    task: str
    probability: float
    sensitive_probability: float
    complexity: float


def features(text: str, entities: frozenset[str]) -> set[str]:
    tokens = []
    found = set()
    for token in TOKEN.findall(text.lower().replace(",", "")):
        if NUMBER.fullmatch(token):
            token = "<num>"
        elif token in entities:
            found.add(token)
            token = "<entity>"
        elif token in "+*/%×÷-":
            token = "<op>"
        tokens.append(token)
    result = set(tokens)
    result.update(f"{left}_{right}" for left, right in pairwise(tokens))
    result.add(f"<entities={min(len(found), 2)}>")
    # Several quantities in a long request mark a multi-step word problem
    # rather than a single expression for the calculator.
    numbers = tokens.count("<num>")
    result.add(f"<numbers={min(numbers, 3)}>")
    if len(tokens) > 25:
        result.add("<long>")
        if numbers >= 2:
            result.add("<long+numbers>")
    words = set(tokens)
    personal = bool(words & PERSONAL)
    for domain, terms in DOMAINS.items():
        if words & terms:
            result.add(f"<{domain}>")
            if personal:
                result.add(f"<personal+{domain}>")
    return result


class NaiveBayes:
    def __init__(self, samples: list[tuple[set[str], str]], alpha: float = 0.5):
        self.labels = sorted({label for _, label in samples})
        counts = Counter(label for _, label in samples)
        self.prior = {
            label: math.log(counts[label] / len(samples)) for label in self.labels
        }
        self.vocabulary = set().union(*(found for found, _ in samples))
        self.likelihood: dict[str, dict[str, float]] = {}
        self.unseen: dict[str, float] = {}
        for label in self.labels:
            frequency: Counter[str] = Counter()
            for found, other in samples:
                if other == label:
                    frequency.update(found)
            total = sum(frequency.values()) + alpha * len(self.vocabulary)
            self.likelihood[label] = {
                word: math.log((count + alpha) / total)
                for word, count in frequency.items()
            }
            self.unseen[label] = math.log(alpha / total)

    def probabilities(self, found: set[str]) -> dict[str, float]:
        known = found & self.vocabulary
        scores = {
            label: self.prior[label]
            + sum(
                self.likelihood[label].get(word, self.unseen[label]) for word in known
            )
            for label in self.labels
        }
        top = max(scores.values())
        exponent = {label: math.exp(score - top) for label, score in scores.items()}
        total = sum(exponent.values())
        return {label: value / total for label, value in exponent.items()}


class IntentModel:
    def __init__(self, rows: list[list[object]], entities: frozenset[str]) -> None:
        self.entities = entities
        samples = [(features(str(row[0]), entities), row) for row in rows]
        self.tasks = NaiveBayes([(found, str(row[1])) for found, row in samples])
        self.sensitive = NaiveBayes(
            [(found, "yes" if row[3] else "no") for found, row in samples]
        )
        # Sensitive requests abstain before planning, so they do not inform
        # the complexity estimate of answerable open-ended requests.
        open_rows = [row for row in rows if row[1] in OPEN_TASKS and not row[3]]
        self.mean = {
            task: sum(float(str(row[2])) for row in open_rows if row[1] == task)
            / sum(row[1] == task for row in open_rows)
            for task in OPEN_TASKS
        }
        # Least-squares slope of the residual complexity on request length.
        lengths = [len(str(row[0]).split()) for row in open_rows]
        self.mean_words = sum(lengths) / len(lengths)
        residuals = [float(str(row[2])) - self.mean[str(row[1])] for row in open_rows]
        spread = sum((length - self.mean_words) ** 2 for length in lengths)
        self.slope = (
            sum(
                (length - self.mean_words) * residual
                for length, residual in zip(lengths, residuals, strict=True)
            )
            / spread
            if spread
            else 0.0
        )

    def predict(self, text: str) -> Prediction:
        found = features(text, self.entities)
        tasks = self.tasks.probabilities(found)
        task = max(tasks, key=lambda label: tasks[label])
        analysis = tasks["analysis"] / max(1e-9, tasks["analysis"] + tasks["general"])
        complexity = (
            self.mean["general"] * (1 - analysis)
            + self.mean["analysis"] * analysis
            + self.slope * (len(text.split()) - self.mean_words)
        )
        return Prediction(
            task,
            tasks[task],
            self.sensitive.probabilities(found)["yes"],
            round(min(1.0, max(0.0, complexity)), 4),
        )


@lru_cache(maxsize=1)
def model(entities: frozenset[str]) -> IntentModel:
    return IntentModel(json.loads(TRAINING.read_text(encoding="utf-8")), entities)


VALUE = r"(\d+(?:\.\d+)?)"
PHRASES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), replacement)
    for pattern, replacement in (
        (
            rf"{VALUE}\s*(?:%|percent)\s+(?:[a-z]+\s+)?(?:of|on)\s+{VALUE}",
            r"(\1 * \2 / 100)",
        ),
        (rf"half\s+of\s+{VALUE}", r"(\1 / 2)"),
        (rf"square\s+of\s+{VALUE}", r"(\1 * \1)"),
        (rf"{VALUE}\s+squared", r"(\1 * \1)"),
        (
            rf"(?:subtract|take)\s+{VALUE}\s+(?:away\s+)?from\s+{VALUE}",
            r"(\2 - \1)",
        ),
        (rf"{VALUE}\s*/\s*{VALUE}\s+of\s+{VALUE}", r"(\1 / \2 * \3)"),
        (rf"divide\s+{VALUE}\s+by\s+{VALUE}", r"(\1 / \2)"),
        (
            rf"remainder\s+(?:of|when)\s+{VALUE}\s+(?:is\s+)?divided\s+by\s+{VALUE}",
            r"(\1 % \2)",
        ),
        (
            (
                rf"(?:add|sum\s+of|total\s+of|multiply|product\s+of|difference\s+between)"
                rf"\s+{VALUE}\s+(?:and|to|by|with)\s+{VALUE}"
            ),
            "<pair>",
        ),
        (r"\bmultiplied\s+by\b|\btimes\b|×|(?<=\d)\s*x\s*(?=\d)", " * "),
        (r"\bdivided\s+by\b|\bover\b|÷", " / "),
        (r"\bplus\b", " + "),
        (r"\bminus\b", " - "),
        (r"\bmod(?:ulo)?\b", " % "),
    )
)
PAIR = {
    "add": "+",
    "sum": "+",
    "total": "+",
    "multiply": "*",
    "product": "*",
    "difference": "-",
}
SPAN = re.compile(r"[0-9+*/%(). \-]+")


def expression(text: str) -> str | None:
    """Rewrite common arithmetic phrasing into a calculator expression."""
    lower = text.lower().replace(",", "")
    for pattern, replacement in PHRASES:
        if replacement == "<pair>":
            lower = pattern.sub(
                lambda match: f"({match[1]} {PAIR[match[0].split()[0]]} {match[2]})",
                lower,
            )
        else:
            lower = pattern.sub(replacement, lower)
    spans = [
        span.strip()
        for span in SPAN.findall(lower)
        if re.search(r"\d", span) and re.search(r"[+*/%-]", span.strip(" .-"))
    ]
    if not spans:
        return None
    return " ".join(max(spans, key=len).strip(" .").split())


QUANTITY = re.compile(r"\d+(?:\.\d+)?")


def uses_every_number(text: str, expr: str) -> bool:
    """True when the expression keeps every quantity written in the request."""
    remaining = QUANTITY.findall(expr)
    for number in QUANTITY.findall(text.replace(",", "")):
        if number not in remaining:
            return False
        remaining.remove(number)
    return True


def entities(text: str, catalog: frozenset[str]) -> list[str]:
    seen: list[str] = []
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in catalog and word not in seen:
            seen.append(word)
    return seen
