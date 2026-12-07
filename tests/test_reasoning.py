"""Word problems, document answerability and the checks that follow them."""

import asyncio
from datetime import date

import pytest

from neuroroute.answerability import FULL, grade
from neuroroute.components import (
    Corpus,
    Output,
    analyze,
    date_note,
    key_terms,
    registry,
    stem,
)
from neuroroute.engine import Budget, Engine
from neuroroute.explain import explain
from neuroroute.reasoning import final_number, is_word_problem, repair, wrong_steps

PENCILS = (
    "A school buys 12 boxes of 24 pencils and gives 5 pencils to each of its 48 "
    "pupils. How many pencils are left?"
)
HANDBOOK = "docs: who maintains the batch compute tier?"


class Scripted:
    """A model that returns its replies in order and then repeats the last one."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    async def __call__(self, facts, deps, tokens, timeout):
        self.calls.append(facts)
        text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return Output("answer", text, tokens=20, token_confidence=0.9)


def run(*models, text=PENCILS, budget=None, **options):
    engine = Engine(registry(Corpus(), providers=models))
    result = asyncio.run(
        engine.infer(
            text, budget=budget or Budget(timeout_ms=60000, units=60), **options
        )
    )
    return engine, result


@pytest.mark.parametrize(
    "text",
    [
        PENCILS,
        "Tom is twice as old as Ann. Ann is 14 years old today. How old is Tom?",
    ],
)
def test_word_problems_are_recognised(text):
    assert is_word_problem(text) and analyze(text).word_problem
    assert analyze(text).task == "analysis"


@pytest.mark.parametrize(
    "text",
    [
        "what is 25 percent of 80",
        "Who was president of the United States in 1990 and in 2000, and why?",
        "What is the capital of France?",
        "How many moons orbit Mars?\nA) 1\nB) 2\nC) 3\nD) 4\nAnswer with the letter only.",
    ],
)
def test_other_requests_are_not_word_problems(text):
    assert not analyze(text).word_problem


def test_calculator_finds_wrong_steps_only():
    assert wrong_steps("3 * 8 = 25\n25 - 5 = 20") == [("3 * 8", 25.0, 24.0)]
    right = "$1,200 x 3 = $3600\n10 / 3 = 3.33\n25% * 80 = 20\n175 - (40) - 25 = 175 - 65 = 110"
    assert wrong_steps(right) == []


def test_repair_corrects_only_a_wrong_final_calculation():
    fixed = repair("2 * 16 + 2 * 8 = 40\nAnswer: 40")
    assert final_number(fixed) == 48 and "not 40" in fixed
    used_later = "3 * 8 = 25\n25 - 5 = 20\nAnswer: 20"
    assert repair(used_later) == used_later


@pytest.mark.parametrize(
    ("text", "value"), [("Answer: $1,234.", 1234), ("**Answer:** 18 eggs", 18)]
)
def test_final_number_reads_the_answer_line(text, value):
    assert final_number(text) == value


def test_two_models_reaching_the_same_number_raise_confidence():
    tiny, small, large = Scripted("7"), Scripted("Answer: 48"), Scripted("Answer: 48")
    engine, result = run(tiny, small, large, profile="quality")
    check = result["verification"]
    assert result["answer"] == "Answer: 48"
    assert check["checks"] == ["solutions_agree"] and check["confidence"] == 1
    # Agreement is evidence, not proof.
    assert check["status"] == "unverified"
    assert (len(tiny.calls), len(small.calls), len(large.calls)) == (0, 1, 1)
    assert any("same number" in note for note in explain(result, engine.registry))


def test_different_solutions_keep_the_stronger_model_and_warn():
    tiny, small, large = Scripted("7"), Scripted("Answer: 1"), Scripted("Answer: 50")
    _, result = run(tiny, small, large, profile="quality")
    assert final_number(result["answer"]) == 50
    assert result["verification"]["checks"] == ["solutions_disagree"]
    assert result["usage"]["models"] == 2


def test_balanced_profile_does_not_pay_for_a_cross_check():
    _, result = run(Scripted("7"), Scripted("Answer: 1"), Scripted("Answer: 50"))
    assert result["usage"]["models"] == 1


def test_cross_check_never_exceeds_the_budget():
    _, result = run(
        Scripted("7"),
        Scripted("Answer: 1"),
        Scripted("Answer: 50"),
        budget=Budget(timeout_ms=60000, units=16),
        profile="quality",
    )
    assert result["status"] == "accepted" and result["usage"]["models"] == 1
    assert result["usage"]["units"] <= 16


def test_fixed_baselines_are_not_cross_checked():
    _, result = run(Scripted("7"), Scripted("1"), Scripted("2"), policy="strong")
    assert result["usage"]["models"] == 1


@pytest.mark.parametrize(
    "question",
    [
        "who founded atlas",
        "how much does atlas cost",
        "what is the price of relay",
        "when was relay launched",
        "where is the atlas tier hosted",
        "who maintains the batch compute tier",
        "which tier does not handle interactive requests",
    ],
)
def test_missing_facts_are_never_marked_verified(question):
    _, result = run(text="docs: " + question)
    assert result["verification"].get("status") != "passed"


@pytest.mark.parametrize(
    ("question", "passage"),
    [
        ("who fled from Italy", "Several monks fled to Italy with Robert."),
        ("what is France a region of", "Normandy is a region in France."),
        ("what is harder than X", "Thus nothing is harder than X."),
        ("when did the shop open", "The shop did open with a party."),
        ("What is packet switching?", "Packet switching was studied in Utah."),
    ],
)
def test_role_negation_and_kind_mismatches_are_not_full_support(question, passage):
    terms = key_terms(question)
    assert grade(question, terms, [passage], stem) != FULL


def test_a_lookup_phrase_needs_fewer_matching_words_than_a_question():
    passage = "Relay handles interactive requests."
    terms = {"interactive", "request"}
    assert terms == key_terms("interactive requests")
    assert grade("interactive requests", terms, [passage], stem) == FULL
    question = "What are interactive requests?"
    assert grade(question, terms, [passage], stem) != FULL


def test_direct_handbook_questions_stay_verified():
    for question in (
        "docs: which tier handles interactive requests?",
        "docs: how long is execution metadata retained?",
        "docs: which is the batch compute tier?",
    ):
        _, result = run(text=question)
        assert result["verification"]["status"] == "passed", question


@pytest.mark.parametrize(
    ("reply", "status"), [("NO", "abstained"), ("YES", "accepted")]
)
def test_largest_model_judges_a_partly_matching_passage(reply, status):
    models = Scripted("7"), Scripted("YES"), Scripted(reply)
    _, result = run(*models, text=HANDBOOK)
    assert result["status"] == status
    assert result["verification"]["status"] != "passed"
    assert [len(model.calls) for model in models] == [0, 0, 1]
    assert models[2].calls[0].passage_check


def test_unfinished_solution_is_not_repaired():
    async def cut_off(facts, deps, tokens, timeout):
        return Output("answer", "12 * 24 = 288\n48 * 5 = 2", tokens=9, truncated=True)

    _, result = run(cut_off)
    assert "Calculator check" not in result["answer"]
    assert "answer_truncated" in result["verification"]["checks"]


def test_the_date_is_added_only_when_the_question_needs_it():
    assert str(date.today().year) in date_note("How old is the Eiffel Tower today?")
    assert date_note("What is the capital of Japan?") == ""
    # Given the date, models present old news as current.
    assert date_note("Who is currently the prime minister of the UK?") == ""


def test_answers_about_current_events_carry_a_warning():
    async def reply(facts, deps, tokens, timeout):
        return Output("answer", "Someone.", tokens=3, token_confidence=0.99)

    engine, result = run(reply)
    for text, warned in (
        ("Who is the current mayor?", True),
        ("Who wrote Emma?", False),
    ):
        notes = explain(result, engine.registry, text)
        assert any("out of date" in note for note in notes) is warned
