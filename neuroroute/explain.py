"""Plain-language account of an execution, built only from its recorded events."""

from __future__ import annotations

from typing import cast

from .components import NEEDS_NEWS, Component
from .engine import Outcome

TOOL_REASONS = {
    "arithmetic": "The request is exact arithmetic, so the calculator answered it instead of a model.",
    "lookup": "The request names one catalog record, so it was read directly instead of asking a model.",
    "catalog_comparison": "The two catalog records were read in parallel and compared without a model.",
}
ENDINGS = {
    "answer_released_unverified": "The answer was released, but nothing independent confirmed it.",
    "best_earlier_answer_released": "Escalation did not produce a better answer, so the best earlier one was released unverified.",
    "passage_does_not_answer": "The closest passage does not state the answer, so it stopped instead of guessing.",
    "no_feasible_graph": "No remaining path fitted the time, compute, model, tool or token limits.",
    "no_eligible_graph": "No installed component can answer this kind of request.",
    "no_matching_evidence": "No indexed document matched, so it stopped instead of guessing.",
    "providers_unavailable": "Every suitable model is cooling down after repeated failures.",
    "independent_verification_unavailable": "This looks like personal medical, legal or financial advice, which it cannot verify.",
    "fixed_model_baseline": "This is the fixed baseline: one model call and no checks.",
    "revision_budget_exhausted": "The allowed number of retries was used up.",
    "execution_or_verification_failed": "Every available path failed or was rejected by a check.",
}


def explain(
    outcome: Outcome, registry: dict[str, Component], text: str = ""
) -> list[str]:
    trace = cast(list[dict], outcome["trace"])
    notes: list[str] = []
    task = str(outcome["task"])

    def label(id: str) -> str:
        return registry[id].model_name or id if id in registry else id

    attempt = -1
    for event in trace:
        kind = event["event"]
        if kind == "graph":
            attempt += 1
            ids = [node["id"] for node in event["nodes"]]
            last = ids[-1]
            why = event["rationale"]
            if attempt:
                notes.append(
                    f"Retry {attempt} used {' → '.join(label(id) for id in ids)}."
                )
            elif outcome.get("policy") != "dynamic":
                notes.append(f"The fixed pipeline always runs {label(last)}.")
            elif task in TOOL_REASONS:
                notes.append(TOOL_REASONS[task])
            elif task == "knowledge":
                notes.append(
                    "The question is about the indexed documents, so it searched them first"
                    + (
                        f" and gave the passages to {label(last)}."
                        if registry[last].family == "model"
                        else " and quoted the best passage without a model."
                    )
                )
            elif why["strategy"] == "cascade":
                notes.append(
                    f"The question looks easy (complexity {outcome['complexity']}), so it started with {label(last)} and kept room to escalate."
                )
            elif why["strategy"] == "predicted_escalation":
                chance = round(100 * why["plans"][0]["chance_first_answer_kept"])
                notes.append(
                    f"A smaller model had only a {chance}% chance of a sure answer, so it went straight to {label(last)}."
                )
            elif why["strategy"] == "first_model_only":
                notes.append(
                    f"{label(last)} usually gives the same answer as the stronger model here, so it answered alone."
                )
            elif outcome["modality"] == "text":
                notes.append(
                    f"Complexity is {outcome['complexity']}, so it chose {label(last)} from {why['feasible_candidates']} eligible path(s)."
                )
            else:
                notes.append(f"The attachment needs {label(ids[0])}.")
            if why["budget_rejections"]:
                notes.append(
                    f"{why['budget_rejections']} other path(s) did not fit the remaining limits."
                )
        elif kind == "provider_skipped":
            notes.append(
                f"{label(event['component'])} was skipped because it failed repeatedly and is cooling down."
            )
        elif kind == "node" and event["status"] in ("failed", "timed_out"):
            detail = str(event.get("failure", "error")).replace("_", " ")
            notes.append(
                f"{label(event['component'])} {event['status'].replace('_', ' ')} ({detail})."
            )
        elif kind == "verification" and event.get("next_action") == "replan":
            checks = ", ".join(event["checks"]).replace("_", " ")
            notes.append(f"The answer was not accepted: {checks}.")
        elif kind == "tool_escalation":
            notes.append("The model asked for a tool, so the plan was rebuilt with it.")
        elif kind == "passage_check" and event.get("answered"):
            notes.append(
                f"The passage only partly matches the question, so {label(event['component'])} was asked whether it answers it. It said yes."
            )
    reason = str(outcome["reason"])
    checks = cast(dict, outcome["verification"]).get("checks", [])
    if "solutions_agree" in checks:
        notes.append(
            "The calculator rechecked the steps and separate solutions reached the same number."
        )
    elif "solutions_disagree" in checks:
        notes.append(
            "Separate solutions reached different numbers, so treat this answer with care."
        )
    if reason == "verification_threshold_met":
        notes.append(
            "The quoted passage matches its source and covers the question."
            if task == "knowledge"
            else "The result is exact, so no further check was needed."
        )
    elif reason in ENDINGS:
        notes.append(ENDINGS[reason])
    if (
        task in ("general", "analysis")
        and outcome["answer"]
        and NEEDS_NEWS.search(text)
    ):
        notes.append("Local models have no live data, so this may be out of date.")
    return notes
