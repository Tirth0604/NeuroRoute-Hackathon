import asyncio

import pytest

from neuroroute.components import Corpus, analyze, registry
from neuroroute.engine import Engine
from neuroroute.intent import expression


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
