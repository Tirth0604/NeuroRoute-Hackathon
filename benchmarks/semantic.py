"""Evaluate real entailment and calibrate on disjoint, labeled fixture topics."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from zipfile import ZipFile

from neuroroute.calibration import Calibration, Sample, fit, fit_logistic, metrics
from neuroroute.semantic import (
    CONTRADICTION_THRESHOLD,
    SUPPORT_THRESHOLD,
    Classifier,
    load_classifier,
)

# Each premise is followed by an entailment, a contradiction, and a neutral claim.
TRAIN = [
    (
        "The bakery closes at 6 pm on Sundays.",
        "Sunday closing time is 6 pm.",
        "It closes at 9 pm on Sunday.",
        "It opens at 8 am on Sunday.",
    ),
    (
        "The bus carried 28 passengers to Hilltown.",
        "Twenty-eight passengers reached Hilltown by bus.",
        "The bus carried no passengers.",
        "The driver stopped for fuel.",
    ),
    (
        "Both test machines run the same Linux distribution.",
        "The two machines use identical Linux distributions.",
        "Neither machine runs Linux.",
        "Both machines have eight cores.",
    ),
    (
        "The museum loan lasts six months.",
        "The museum loan runs for half a year.",
        "The loan lasts only two months.",
        "The museum insured the loan.",
    ),
    (
        "The workshop was postponed due to snow.",
        "Snow delayed the workshop.",
        "The workshop took place on its original date.",
        "The workshop was rescheduled for Friday.",
    ),
    (
        "A replacement valve is included in the repair kit.",
        "The repair kit contains a spare valve.",
        "The kit contains no replacement valve.",
        "The valve is made of brass.",
    ),
    (
        "Customers pay a fee only for overnight delivery.",
        "Overnight delivery is the only service with the fee.",
        "Standard delivery also incurs the fee.",
        "The overnight fee is five dollars.",
    ),
    (
        "The first pipe delivers cold water and the second delivers hot water.",
        "The second pipe supplies hot water.",
        "The second pipe supplies cold water.",
        "The first pipe has a leak.",
    ),
    (
        "Jules submitted the proposal before Priya submitted hers.",
        "Priya submitted after Jules.",
        "Priya submitted before Jules.",
        "Priya used the online portal.",
    ),
    (
        "All three failed drives were replaced.",
        "Three failed drives were swapped out.",
        "One of the three failed drives was left in place.",
        "The replacement drives use flash memory.",
    ),
    (
        "The observatory was closed throughout March.",
        "Visitors could not enter the observatory in March.",
        "Visitors could enter the observatory during March.",
        "The observatory closed for maintenance.",
    ),
    (
        "Nora made no purchases during the trip.",
        "Nora did not buy anything on the trip.",
        "Nora bought a ticket during the trip.",
        "Nora received a refund after the trip.",
    ),
]

VALIDATION = [
    (
        "The library lends tablets for seven days.",
        "A patron can borrow a tablet for a week.",
        "The tablet loan lasts one day.",
        "Tablet loans can be renewed online.",
    ),
    (
        "The three sample jars were all empty.",
        "None of the three jars contained anything.",
        "At least one sample jar was full.",
        "The empty jars were made of glass.",
    ),
    (
        "Server B finished the export before Server A.",
        "Server A completed the export later than Server B.",
        "Server A finished exporting first.",
        "Server B wrote its export as CSV.",
    ),
    (
        "The north gate opens only on weekends.",
        "Whenever the north gate opens, it is a weekend.",
        "The north gate opens on weekdays.",
        "The north gate closes at dusk.",
    ),
    (
        "The charity collected forty blankets and ten coats.",
        "It collected four times as many blankets as coats.",
        "It collected fewer blankets than coats.",
        "The blankets were donated to a shelter.",
    ),
    (
        "The course has no final exam.",
        "There is no final examination for the course.",
        "A final exam is required for the course.",
        "Students take two quizzes.",
    ),
    (
        "The trail reopens after repairs are completed.",
        "The trail opens again once repairs are finished.",
        "The trail reopens before repairs are complete.",
        "Repairs will take three weeks.",
    ),
    (
        "A rider must present a receipt to get a refund.",
        "A receipt is required for a rider's refund.",
        "Riders can get a refund without a receipt.",
        "Refunds take two working days.",
    ),
    (
        "Water in the west tank is checked every Tuesday.",
        "The west tank undergoes a weekly Tuesday check.",
        "The west tank is never checked on Tuesdays.",
        "The check measures water temperature.",
    ),
    (
        "The theatre sold all balcony seats.",
        "No balcony tickets remain available.",
        "At least one balcony seat went unsold.",
        "Orchestra seats also sold out.",
    ),
    (
        "The city switched all four ferries to electric propulsion.",
        "Every one of the four ferries now uses electric propulsion.",
        "One of the four ferries still uses only diesel.",
        "The ferries charge batteries at Pier Two.",
    ),
    (
        "The alarm sounded after one sensor detected smoke.",
        "A sensor detected smoke before the alarm went off.",
        "The alarm sounded before any smoke was detected.",
        "The sensor was mounted in the kitchen.",
    ),
]

HELDOUT = [
    (
        "Only two pumps are connected to the backup circuit.",
        "The backup circuit has exactly two pumps connected to it.",
        "Three pumps are connected to the backup circuit.",
        "Both pumps are made by the same company.",
    ),
    (
        "The appeal was filed after the deadline had passed.",
        "The appeal was submitted late.",
        "The appeal was submitted before the deadline.",
        "The appeal concerned a zoning decision.",
    ),
    (
        "The greenhouse uses rainwater collected from its roof.",
        "Roof runoff is collected for greenhouse use.",
        "The greenhouse never uses rainwater.",
        "Rainwater is stored in a concrete tank.",
    ),
    (
        "The contract includes free support for the first year.",
        "Support is free during year one.",
        "Support costs extra in the first year.",
        "Support is available on public holidays.",
    ),
    (
        "The train stopped at both Redhill and Greenfield.",
        "The train made stops in Redhill and Greenfield.",
        "The train skipped Greenfield.",
        "The train stopped at a third station.",
    ),
    (
        "One pilot stayed behind while the other flew the aircraft.",
        "Only one of the two pilots flew the aircraft.",
        "Both pilots flew the aircraft on that trip.",
        "The pilot who stayed behind was a trainee.",
    ),
    (
        "All packages in the cold room contain insulin.",
        "Every package in the cold room contains insulin.",
        "One package in the cold room contains no insulin.",
        "The packages contain glass vials.",
    ),
    (
        "The garden has fifty pear trees and ten apple trees.",
        "There are more pear trees than apple trees.",
        "There are fewer pear trees than apple trees.",
        "The apple trees were planted last year.",
    ),
    (
        "The team removed the temporary barrier once the paint dried.",
        "The paint dried before the temporary barrier was removed.",
        "The barrier was removed before the paint dried.",
        "The barrier was made of plastic.",
    ),
    (
        "The inventory excludes items awaiting inspection.",
        "Items still awaiting inspection are left out of the inventory.",
        "The inventory includes items still awaiting inspection.",
        "Inspections are performed every Friday.",
    ),
    (
        "The printer jammed twice during the overnight shift.",
        "The printer had two jams overnight.",
        "The printer did not jam overnight.",
        "The second jam involved a torn sheet.",
    ),
    (
        "The two copies are identical except for their covers.",
        "The copies have different covers and otherwise match.",
        "The copies differ in their main text.",
        "The second copy has a blue cover.",
    ),
    (
        "Subscribers can cancel online at any time.",
        "Online cancellation is always available to subscribers.",
        "Subscribers cannot cancel online.",
        "Cancellation refunds the remaining balance.",
    ),
    (
        "The left chamber contains nitrogen and the right chamber is empty.",
        "There is nitrogen in the left chamber.",
        "Both chambers contain nitrogen.",
        "The left chamber is made of steel.",
    ),
    (
        "Delivery is delayed until the road reopens.",
        "The delivery must wait for the road to reopen.",
        "The delivery can proceed while the road is closed.",
        "The road closed because of flooding.",
    ),
    (
        "No batteries were included with the remote control.",
        "The remote came without batteries.",
        "The remote came with batteries.",
        "The remote takes two AA batteries.",
    ),
]

LABELS = ("entailment", "contradiction", "neutral")
TASK = "semantic_entailment"
SUPPORT_GRID = (0.80, 0.85, 0.90, 0.95, 0.97, 0.98, 0.99, 0.995, 1.0)
MAX_VALIDATION_FALSE_ACCEPT_RATE = 0.05


def support_counts(rows: list[dict], threshold: float) -> dict[str, int]:
    supported = sum(row["label"] == "entailment" for row in rows)
    accepted = [
        row
        for row in rows
        if row["scores"]["entailment"] >= threshold
        and row["scores"]["contradiction"] < CONTRADICTION_THRESHOLD
    ]
    true_accepts = sum(row["label"] == "entailment" for row in accepted)
    return {
        "supported": supported,
        "unsupported": len(rows) - supported,
        "supported_accepts": true_accepts,
        "false_accepts": len(accepted) - true_accepts,
        "rejected": len(rows) - len(accepted),
    }


def support_policy(validation: list[dict], heldout: list[dict]) -> dict:
    candidates = [
        (threshold, support_counts(validation, threshold)) for threshold in SUPPORT_GRID
    ]
    eligible = [
        (threshold, counts)
        for threshold, counts in candidates
        if counts["false_accepts"]
        <= counts["unsupported"] * MAX_VALIDATION_FALSE_ACCEPT_RATE
    ]
    if not eligible:
        raise ValueError("no support threshold satisfies the validation bound")
    selected, counts = max(
        eligible,
        key=lambda item: (
            item[1]["supported_accepts"],
            -item[1]["false_accepts"],
            item[0],
        ),
    )
    return {
        "grid": list(SUPPORT_GRID),
        "max_validation_false_accept_rate": MAX_VALIDATION_FALSE_ACCEPT_RATE,
        "selected_threshold": selected,
        "validation": counts,
        "heldout_previous": support_counts(heldout, 0.80),
        "deployed_threshold": SUPPORT_THRESHOLD,
        "heldout_deployed": support_counts(heldout, SUPPORT_THRESHOLD),
        "heldout_selected": support_counts(heldout, selected),
    }


def collect(predict, fixtures):
    rows = []
    for index, (premise, *claims) in enumerate(fixtures):
        values, _ = predict([(premise, claim) for claim in claims], 1536)
        for label, probabilities in zip(LABELS, values, strict=True):
            rows.append({"topic": index, "label": label, "scores": probabilities})
    return rows


def collect_anli(
    predict: Classifier, archive: ZipFile, split: str, seen: set[str]
) -> list[dict]:
    label_names = {"e": "entailment", "c": "contradiction", "n": "neutral"}
    rng = random.Random(9462)
    result = []
    for round_id in ("R1", "R2", "R3"):
        name = next(
            name
            for name in archive.namelist()
            if name.endswith(f"/{round_id}/{split}.jsonl")
        )
        with archive.open(name) as file:
            records = [json.loads(line) for line in file]
        rng.shuffle(records)
        counts = dict.fromkeys(label_names, 0)
        for row in records:
            context, hypothesis, label = row["context"], row["hypothesis"], row["label"]
            normalized = " ".join(context.casefold().split())
            if label not in counts or counts[label] >= 20 or normalized in seen:
                continue
            if len(context) + len(hypothesis) > 1500:
                continue
            try:
                predicted, _ = predict([(context, hypothesis)], 512)
            except ValueError as exc:
                if str(exc) != "semantic_input_budget_exceeded":
                    raise
                continue
            result.append(
                {"round": round_id, "label": label_names[label], "scores": predicted[0]}
            )
            seen.add(normalized)
            counts[label] += 1
            if sum(counts.values()) == 60:
                break
        if sum(counts.values()) != 60:
            raise ValueError(f"Not enough distinct examples in {round_id}/{split}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--anli-zip", type=Path)
    args = parser.parse_args()
    classifier = load_classifier(args.model_dir)
    if args.anli_zip:
        seen: set[str] = set()
        with ZipFile(args.anli_zip) as archive:
            # Reserve test premises first to keep repeated contexts out of fitting.
            heldout = collect_anli(classifier, archive, "test", seen)
            validation = collect_anli(classifier, archive, "dev", seen)
            training = collect_anli(classifier, archive, "train", seen)
    else:
        training = collect(classifier, TRAIN)
        validation = collect(classifier, VALIDATION)
        heldout = collect(classifier, HELDOUT)

    def scores(rows) -> list[Sample]:
        return [
            (row["scores"]["entailment"], row["label"] == "entailment") for row in rows
        ]

    def measure(rows: list[Sample], mapping: Calibration | None) -> dict[str, float]:
        predicted = []
        for score, label in rows:
            changed = mapping.predict(TASK, score) if mapping else None
            predicted.append((score if changed is None else changed, label))
        return metrics(predicted)

    candidates = {
        "raw": None,
        "logistic": fit_logistic(TASK, scores(training)),
        "isotonic": fit(TASK, scores(training)),
    }
    validation_metrics = {
        name: measure(scores(validation), model) for name, model in candidates.items()
    }
    selected = min(
        validation_metrics, key=lambda name: validation_metrics[name]["brier"]
    )
    if (
        validation_metrics["raw"]["brier"] - validation_metrics[selected]["brier"]
        < 0.002
    ):
        selected = "raw"
    mapping = candidates[selected]
    raw = scores(heldout)
    legacy = json.loads(
        Path("benchmarks/calibration-results.json").read_text(encoding="utf-8")
    )
    summary = {
        "model": "cross-encoder/nli-MiniLM2-L6-H768@c847a3c (ONNX AVX2)",
        "scope": "single-claim entailment against a supplied source",
        "dataset": "ANLI 1.0, 20 per class and round, premise-disjoint"
        if args.anli_zip
        else "Original English fixtures, topic-disjoint",
        "calibrations": [legacy["calibration"]] + ([mapping.json()] if mapping else []),
        "selected_method": selected,
        "training_cases": len(training),
        "validation_cases": len(validation),
        "heldout_cases": len(heldout),
        "validation_metrics": validation_metrics,
        "heldout_label_accuracy": sum(
            max(row["scores"], key=row["scores"].get) == row["label"] for row in heldout
        )
        / len(heldout),
        "heldout_supported_threshold": SUPPORT_THRESHOLD,
        "heldout_false_accepts": sum(
            score >= SUPPORT_THRESHOLD and not label for score, label in raw
        ),
        "heldout_supported_accepts": sum(
            score >= SUPPORT_THRESHOLD and label for score, label in raw
        ),
        "heldout_raw": measure(raw, None),
        "heldout_selected": measure(raw, mapping),
        "support_policy": support_policy(validation, heldout),
    }
    if not args.anli_zip:
        summary.update(training=training, validation=validation, heldout=heldout)
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        {
            key: value
            for key, value in summary.items()
            if key not in ("training", "validation", "heldout", "calibrations")
        }
    )


if __name__ == "__main__":
    main()
