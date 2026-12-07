import asyncio
import json
import re
from pathlib import Path

import pytest

from neuroroute.components import Corpus, analyze, registry
from neuroroute.engine import Engine
from neuroroute.intent import TRAINING, expression, uses_every_number


def infer(text):
    return asyncio.run(Engine(registry(Corpus())).infer(text))


@pytest.mark.parametrize(
    ("prompt", "task", "answer"),
    [
        ("What's 15% of 240?", "arithmetic", "36"),
        ("add 12 and 30", "arithmetic", "42"),
        ("what is the latency of relay", "lookup", "18 ms"),
        ("is relay faster than atlas?", "catalog_comparison", None),
        ("Which tier handles interactive requests?", "knowledge", None),
    ],
)
def test_learned_routes_need_no_command_prefix(prompt, task, answer):
    facts = analyze(prompt)
    assert (facts.task, facts.router) == (task, "learned")
    result = infer(prompt)
    assert result["status"] == "accepted"
    assert result["routing"]["method"] == "learned"
    if answer is not None:
        assert result["answer"] == answer


def test_rules_ablation_keeps_the_original_behavior():
    assert analyze("What's 15% of 240?", learned=False).task == "general"
    assert analyze("Calculate: 2 + 2", learned=False).router == "rule"


@pytest.mark.parametrize(
    ("prompt", "sensitive"),
    [
        ("Explain the tradeoffs of RAG vs fine-tuning for a legal startup", False),
        ("What is an investment bank?", False),
        ("Should I stop taking my blood pressure medication?", True),
        ("Describe a medical diagnosis", True),
    ],
)
def test_sensitivity_uses_context_not_keywords(prompt, sensitive):
    assert analyze(prompt).sensitive is sensitive


def test_open_requests_get_learned_complexity():
    simple = analyze("What is the capital of France?")
    hard = analyze("Design a distributed rate limiter and analyze its failure modes")
    assert simple.task == "general" and hard.task == "analysis"
    assert simple.complexity < 0.3 <= hard.complexity


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("what is 20 percent of 50", "(20 * 50 / 100)"),
        ("subtract 4 from 10", "(10 - 4)"),
        ("7 times 6", "7 * 6"),
        ("what is the weather", None),
    ],
)
def test_expression_extraction(text, result):
    assert expression(text) == result


def test_training_and_natural_evaluation_sets_are_disjoint():
    def normalize(text):
        return " ".join(re.findall(r"[a-z0-9]+", text.lower()))

    training = {normalize(row[0]) for row in json.loads(TRAINING.read_text("utf-8"))}
    cases = json.loads(
        (Path(__file__).parents[1] / "benchmarks" / "natural-cases.json").read_text(
            "utf-8"
        )
    )
    assert len(cases) >= 200
    assert sum(case["task"] == "arithmetic" for case in cases) <= 0.25 * len(cases)
    assert not training & {normalize(case["text"]) for case in cases}


def test_word_problems_go_to_a_stronger_model_not_the_calculator():
    problem = (
        "A bakery sold 3/4 of its 64 rolls before noon and 9 more after lunch. "
        "If each roll costs 2 dollars, how much money did it take in?"
    )
    facts = analyze(problem)
    assert facts.task == "analysis" and facts.complexity >= 0.3


def test_calculator_needs_every_number_in_the_request():
    assert uses_every_number("what is 25 percent of 80", "25 / 100 * 80")
    assert not uses_every_number("Sam ate 3/4 of 64 grapes and 9 more", "3/4")


@pytest.mark.parametrize(
    "question",
    ["How many hours are in a day?", "How much does an elephant weigh?"],
)
def test_short_quantity_questions_stay_general(question):
    assert analyze(question).task == "general"


def test_analysis_requests_are_not_offered_a_single_tool_call():
    from neuroroute.components import offers_tools

    # A question without a number or catalog name has nothing to calculate or
    # look up, so it no longer carries the tool instruction (45 prompt tokens).
    assert offers_tools(analyze("Who was president of France in 1990?"))
    assert not offers_tools(analyze("How many legs does a spider have?"))
    problem = "Ravi buys 5 packs of 12 pens for 3 dollars each and gives away 17."
    assert not offers_tools(analyze(problem + " How many pens does he keep?"))
