"""Evaluate versioned P3 predictions against the fixed splits."""

import argparse
import csv
import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import (
    ConfusionMatrixDisplay, PrecisionRecallDisplay, RocCurveDisplay, roc_auc_score,
)

from log_utils import RESULTS_DIR, log_experiment

DATA = RESULTS_DIR.parent / "data"
METRICS = ("balanced_accuracy", "precision", "recall", "f1", "roc_auc")


def metrics(y, scores, threshold):
    predicted = scores >= threshold
    positive = y == 1
    tp = np.count_nonzero(predicted & positive)
    fp = np.count_nonzero(predicted & ~positive)
    fn = np.count_nonzero(~predicted & positive)
    tn = len(y) - tp - fp - fn
    recall = tp / (tp + fn)
    return np.array([
        (recall + tn / (tn + fp)) / 2,
        tp / max(1, tp + fp),
        recall,
        2 * tp / max(1, 2 * tp + fp + fn),
        roc_auc_score(y, scores),
    ])


def summarize(y, scores, threshold, replicates=1000):
    rng = np.random.default_rng(4433)
    classes = [np.flatnonzero(y == label) for label in (0, 1)]
    samples = []
    for _ in range(replicates):
        sample = np.concatenate([rng.choice(group, len(group)) for group in classes])
        samples.append(metrics(y[sample], scores[sample], threshold))
    bounds = np.percentile(samples, [2.5, 97.5], axis=0).T
    return {
        name: [float(value), *interval.tolist()]
        for name, value, interval in zip(METRICS, metrics(y, scores, threshold), bounds)
    }


def record(name, split, y, scores, threshold):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise ValueError("Use letters, digits, dots, underscores, or hyphens in model names")
    if not 0 <= threshold <= 1 or not np.all(np.isfinite(scores) & (scores >= 0) & (scores <= 1)):
        raise ValueError("Threshold and probabilities must be finite and between 0 and 1")
    if len(y) != len(scores) or set(y) != {0, 1}:
        raise ValueError("Predictions must align with labels covering both classes")
    output = RESULTS_DIR / "model_evaluation"
    output.mkdir(parents=True, exist_ok=True)
    prefix = output / f"{name}-{split}"
    report = Path(f"{prefix}.json")
    historical = RESULTS_DIR / "baseline_metrics.csv"
    if split == "final_test" and historical.exists():
        with historical.open(newline="", encoding="utf-8") as source:
            if any(row["model"] == name for row in csv.DictReader(source)):
                raise ValueError(f"Final-test result already exists for {name}")
    mode = "x" if split == "final_test" else "w"
    with report.open(mode, encoding="utf-8") as destination:
        result = summarize(y, scores, threshold)
        accuracy = float(np.mean((scores >= threshold) == y))
        notes = {"split": split, "threshold": threshold, "metrics_point_low_high": result}
        json.dump({"accuracy": accuracy, **notes}, destination, indent=2)
    log_experiment(name, accuracy, result["precision"][0], result["recall"][0], json.dumps(notes))
    fig, axes = plt.subplots(1, 3, figsize=(12, 4), layout="constrained")
    ConfusionMatrixDisplay.from_predictions(y, scores >= threshold, ax=axes[0], colorbar=False)
    RocCurveDisplay.from_predictions(y, scores, ax=axes[1])
    PrecisionRecallDisplay.from_predictions(y, scores, ax=axes[2])
    fig.savefig(f"{prefix}.png", dpi=140)
    plt.close(fig)
    return result


def aligned_predictions(path, labels, ids):
    scores = {}
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        if not {"id", "probability"} <= set(reader.fieldnames or []):
            raise ValueError("Expected id and probability columns")
        for row in reader:
            card = row["id"]
            if card in scores:
                raise ValueError(f"Duplicate prediction ID: {card}")
            scores[card] = float(row["probability"])
    if set(scores) != set(ids):
        raise ValueError("Prediction IDs must exactly match the selected split")
    return np.array([labels[card] for card in ids]), np.array([scores[card] for card in ids])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--preds", required=True, type=Path)
    parser.add_argument("--split", choices=("dev", "final_test"), default="dev")
    parser.add_argument("--threshold", type=float, default=0.5)
    args = parser.parse_args()
    with (DATA / "features.csv").open(newline="", encoding="utf-8") as source:
        labels = {row["name"]: int(row["label"]) for row in csv.DictReader(source)}
    ids = (DATA / "splits" / f"{args.split}.txt").read_text(encoding="utf-8").splitlines()
    y, scores = aligned_predictions(args.preds, labels, ids)
    print(json.dumps(record(args.name, args.split, y, scores, args.threshold), indent=2))


if __name__ == "__main__":
    main()
