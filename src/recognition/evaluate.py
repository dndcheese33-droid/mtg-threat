"""Evaluate card recognition on labeled holdout images outside the hash database."""

import json
import sys
from pathlib import Path

from recognize import identify


ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "data" / "test-labels.json"
sys.path.insert(0, str(ROOT / "src"))
from log_utils import log_experiment


def main():
    cases = json.loads(LABELS.read_text(encoding="utf-8"))
    with (ROOT / "src" / "recognition" / "card_hashes.json").open(
        "r", encoding="utf-8"
    ) as source:
        reference_ids = {entry["scryfall_id"] for entry in json.load(source)}
    holdout_ids = {Path(case["image"]).stem for case in cases}
    overlap = reference_ids & holdout_ids
    if overlap:
        raise ValueError(f"Train/reference and holdout images overlap: {sorted(overlap)}")

    correct = 0
    predictions = []
    for case in cases:
        try:
            predicted = identify(ROOT / case["image"])["name"]
        except LookupError:
            predicted = ""
        predictions.append(predicted)
        correct += predicted == case["name"]

    total = len(cases)
    accuracy = correct / total if total else 0.0
    # Micro precision and recall are equivalent to accuracy for one-label classification.
    precision = accuracy
    recall = accuracy
    log_path = log_experiment(
        "commander-card-dhash",
        round(accuracy, 4),
        round(precision, 4),
        round(recall, 4),
        f"Separate alternate-printing holdout; {correct}/{total} correct.",
    )
    print(f"Holdout accuracy: {correct}/{total} ({accuracy:.1%})")
    for case, predicted in zip(cases, predictions):
        print(f"expected={case['name']} predicted={predicted or 'no confident match'}")
    print(f"Metrics logged to {log_path}")


if __name__ == "__main__":
    main()
