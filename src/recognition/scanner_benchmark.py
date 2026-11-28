"""Shared, image-only prediction interface for the fixed scanner fixtures."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from PIL import Image

from art_match import ROOT
from evaluate_boards import assigned, iou
from joint_scanner_trial import DEV_SEED, IOU, PROFILES, TEST_SEED, render_trial_frame
from train_board_detector import split_prints, visible_boxes


OUT = ROOT / ".cache/scanner-fixed-frames"


@dataclass(frozen=True)
class Prediction:
    box: tuple
    names: tuple = ()


def fixtures(records, split, count=12):
    """The public benchmark begins with the same previously fixed 12 boards."""
    base = DEV_SEED if split == "dev" else TEST_SEED
    for index in range(count):
        seed = base + index
        frame, cards, quads, _, _ = render_trial_frame(records, seed, PROFILES[index % len(PROFILES)])
        truth = [(cards[i][1], tuple(box)) for i, box in visible_boxes(quads, frame.size, with_indices=True)]
        yield seed, frame, truth


def score(truth, predictions):
    # Match detections one to one by box only. Names are scored after matching.
    matched = assigned(truth, predictions, lambda truth_item, pred: iou(truth_item[1], pred.box), IOU)
    return {
        "visible": len(truth),
        "detected": len(matched),
        "false_boxes": len(predictions) - len(matched),
        "pipeline_top1": sum(pred.names[:1] == (label,) for (label, _), pred in matched),
        "pipeline_top5": sum(label in pred.names[:5] for (label, _), pred in matched),
    }


def measure(records, split, predict):
    rows = []
    for seed, frame, truth in fixtures(records, split):
        start = perf_counter()
        predictions = list(predict(frame))
        elapsed = (perf_counter() - start) * 1000
        rows.append({"seed": seed, "prediction_ms": round(elapsed, 3), **score(truth, predictions)})
    keys = ("visible", "detected", "false_boxes", "pipeline_top1", "pipeline_top5")
    return {"split": split, **{key: sum(row[key] for row in rows) for key in keys},
            "prediction_median_ms": round(float(np.median([row["prediction_ms"] for row in rows])), 3),
            "scenes": rows}


def export(records, split, output):
    if not output.resolve().is_relative_to((ROOT / ".cache").resolve()):
        raise ValueError("Fixture images belong in the ignored project cache")
    output.mkdir(parents=True, exist_ok=True)
    metadata = []
    for seed, frame, truth in fixtures(records, split):
        path = output / f"{split}-{seed}.png"
        frame.save(path)
        metadata.append({"seed": seed, "file": path.name, "truth": truth})
    (output / f"{split}.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf8")
    print(f"Exported {len(metadata)} fixed {split} frames to {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev", choices=("dev", "test"))
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    export(split_prints()[args.split], args.split, args.output)


if __name__ == "__main__":
    main()
