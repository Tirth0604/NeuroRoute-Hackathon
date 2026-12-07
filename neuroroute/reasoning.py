"""Word problems: recognise them, ask for checkable steps and recompute each one."""

from __future__ import annotations

import re

INSTRUCTION = (
    "Solve the problem step by step in short lines. Write every calculation as "
    "an equation with plain numbers, for example 3 * 8 = 24. "
    'Finish with a last line "Answer: <number>".'
)
MAX_TOKENS = 384
NUMBER_WORD = (
    r"two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty"
    r"|fifty|hundred|thousand|half|third|quarter|twice|double|triple|dozen"
)
QUANTITIES = re.compile(rf"\d[\d,]*(?:\.\d+)?|\b(?:{NUMBER_WORD})\b", re.IGNORECASE)
ASKS_NUMBER = re.compile(
    r"\bhow (?:many|much|long|old|far|fast|tall|big|large|heavy)\b"
    r"|\b(?:what|find|calculate|determine)\b[^.?!]*\b(?:total|sum|average|percent\w*"
    r"|number|amount|cost|price|profit|difference|age|speed|distance|area|perimeter"
    r"|value|weight|length|ratio|rate|time|hours|minutes)\b",
    re.IGNORECASE,
)
EQUATION = re.compile(
    r"(?<![\d.)+*/%=-])(?<![\d)+*/%=-] )([\d(][\d .()+*/%\-]*[\d)%])"
    r"[ ]*=[ ]*(-?\d+(?:\.\d+)?)(?![\d. ]*[+*/(%-])"
)
FINAL = re.compile(r"answer\s*(?:is)?\s*:?\D{0,12}?(-?\d+(?:\.\d+)?)", re.IGNORECASE)
ANY_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def is_word_problem(text: str) -> bool:
    return (
        len(text.split()) >= 10
        and len(QUANTITIES.findall(text)) >= 2
        and bool(re.search(r"\d", text))
        and bool(ASKS_NUMBER.search(text))
    )


def plain(text: str) -> str:
    """Strip currency signs, thousands separators and LaTeX from calculations."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    text = text.replace(r"\times", "*").replace(r"\div", "/").replace("÷", "/")
    text = re.sub(r"[$€£\\]|\*\*", "", text)
    return re.sub(r"(?<=\d)\s*[x×]\s*(?=[\d(])", " * ", text)


def final_number(text: str) -> float | None:
    """The stated answer, or the last number when no answer line was written."""
    cleaned = plain(text)
    found = FINAL.findall(cleaned) or ANY_NUMBER.findall(cleaned)
    return float(found[-1]) if found else None


def compute(expression: str) -> float | None:
    from .components import arithmetic

    # "25% * 80" means a percentage here, not a remainder.
    expression = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expression)
    try:
        return arithmetic(expression.strip())
    except (ValueError, ArithmeticError, SyntaxError):
        return None


def wrong_steps(text: str) -> list[tuple[str, float, float]]:
    """Equations whose stated result differs from the calculator's result."""
    wrong = []
    for expression, stated in EQUATION.findall(plain(text)):
        if not re.search(r"[\d)%]\s*[+*/-]\s*[\d(]", expression):
            continue
        exact = compute(expression)
        places = len(stated.partition(".")[2])
        if exact is not None and abs(exact - float(stated)) > max(
            0.51 * 10**-places, 1e-9 * abs(exact)
        ):
            wrong.append((expression.strip(), float(stated), exact))
    return wrong


def repair(text: str) -> str:
    """Correct the answer when its last calculation was set up but added up wrongly."""
    wrong = wrong_steps(text)
    if not wrong:
        return text
    expression, stated, exact = wrong[-1]
    last = EQUATION.findall(plain(text))[-1][0].strip()
    if last != expression or final_number(text) != stated:
        return text
    result = format(round(exact, 4), ".15g")
    return (
        f"{text.rstrip()}\n\nCalculator check: {expression} = {result}, "
        f"not {format(stated, '.15g')}.\nAnswer: {result}"
    )
