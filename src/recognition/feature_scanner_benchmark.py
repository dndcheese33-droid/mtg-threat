"""Score clean-reference board localization and independent crop identification."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from PIL import Image
from threadpoolctl import threadpool_limits

from art_match import ROOT
from feature_board_locator import FeatureBoardLocator
from joint_scanner_trial import DEV_SEED, PROFILES, TEST_SEED, render_trial_frame
from robust_joint_identity import PartIdentityIndex
from scanner_benchmark import Prediction, score
from train_board_detector import split_prints, visible_boxes


def is_perfect(report):
    return (report["visible"] > 0 and report["false_boxes"] == 0
            and all(report[key] == report["visible"] for key in ("detected", "oracle_top1", "pipeline_top1")))


def benchmark(records, split, seed, boards, *, calibrated=False, centered=False, verifier=None,
              interior_evidence=False, crop_landmarks=False):
    verifier_sha256 = None
    if verifier is not None:
        from feature_prediction_verifier import VerifiedFeatureLocator

        source = verifier.read_bytes()
        verifier_sha256 = hashlib.sha256(source).hexdigest()
        locator = VerifiedFeatureLocator(records, json.loads(source))
    else:
        locator = (FeatureBoardLocator(records, appearance_floor=.62, suppress_nested_names=True)
                   if calibrated else FeatureBoardLocator(records))
    evidence = None
    if interior_evidence:
        from feature_board_evidence import FeatureBoardEvidence

        evidence = FeatureBoardEvidence(locator.references)
    index = PartIdentityIndex(records, centered=centered)
    rank_crop = index.rank_names
    if crop_landmarks:
        from crop_landmark_identity import CropLandmarkIdentity

        rank_crop = CropLandmarkIdentity(index, locator).rank_names
    rows = []
    for offset in range(boards):
        board_seed = seed + offset
        frame, planted, quads, canonical, rng = render_trial_frame(records, board_seed, PROFILES[offset % len(PROFILES)])
        eligible = visible_boxes(quads, frame.size, with_indices=True)
        truth = [(planted[i][1], tuple(box)) for i, box in eligible]
        # Both production stages receive pixels only. The second stage is never
        # given the print hint that localization used to construct its crop.
        start = perf_counter()
        candidates = locator.locate(frame)
        if evidence is not None:
            candidates = [item for item in candidates if evidence.accepts(item)]
        localization_ms = (perf_counter() - start) * 1000
        direct = [Prediction(item["bbox"], (item["name"],)) for item in candidates]
        start = perf_counter()
        resolved = [Prediction(item["bbox"], item["blind_names"] if "blind_names" in item
                               else rank_crop(item["image"])) for item in candidates]
        identity_ms = (perf_counter() - start) * 1000
        row = {"seed": board_seed, **score(truth, resolved),
               "reference_guided_top1": score(truth, direct)["pipeline_top1"],
               "oracle_top1": 0, "oracle_top5": 0,
               "localization_ms": localization_ms, "crop_identity_ms": identity_ms,
               "end_to_end_ms": localization_ms + identity_ms}
        for i, _ in eligible:
            quad = (quads[i] + rng.uniform(-2.5, 2.5, (4, 2))).astype(np.float32)
            pixels = cv2.warpPerspective(np.asarray(frame), cv2.getPerspectiveTransform(quad, canonical), (160, 224))
            names = rank_crop(Image.fromarray(pixels))
            name = planted[i][1]
            row["oracle_top1"] += names[:1] == (name,)
            row["oracle_top5"] += name in names
        rows.append(row)
        print(f"{split} board {offset + 1}/{boards}: {row['detected']}/{row['visible']} boxes, "
              f"{row['pipeline_top1']} names, {row['false_boxes']} extra", flush=True)
    metrics = ("visible", "detected", "false_boxes", "pipeline_top1", "pipeline_top5",
               "reference_guided_top1", "oracle_top1", "oracle_top5")
    directory = Path(__file__).parent
    code = ("feature_board_locator.py", "robust_joint_identity.py", "feature_scanner_benchmark.py",
            "joint_scanner_trial.py", "scanner_benchmark.py", "augment_art.py", "train_board_detector.py")
    if verifier is not None:
        code += ("feature_prediction_verifier.py",)
    if interior_evidence:
        code += ("feature_board_evidence.py",)
    if crop_landmarks:
        code += ("crop_landmark_identity.py",)
    versions = {name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in code}
    report = {"split": split, "seed": seed, "boards": len(rows),
              "eligible_definition": "At least 35% of the projected card visible after frame clipping and overlaps.",
              "catalog_printings": len(records), "calibrated": calibrated, "centered": centered,
              "verifier_sha256": verifier_sha256, "interior_evidence": interior_evidence,
              "crop_landmarks": crop_landmarks,
              "scope": "Simulated boards with known clean print references. Detector receives the board pixels and "
                       "gallery. Crop identifier receives warped pixels and the gallery without a print hint.",
              "code_sha256": versions,
              **{key: sum(row[key] for row in rows) for key in metrics},
              "localization_median_ms": round(float(np.median([row["localization_ms"] for row in rows])), 3),
              "crop_identity_median_ms": round(float(np.median([row["crop_identity_ms"] for row in rows])), 3),
              "end_to_end_median_ms": round(float(np.median([row["end_to_end_ms"] for row in rows])), 3),
              "scenes": rows}
    report["perfect"] = is_perfect(report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--seed", type=int, help="Use a separate synthetic challenge seed.")
    parser.add_argument("--boards", type=int, default=12)
    parser.add_argument("--calibrated", action="store_true")
    parser.add_argument("--centered", action="store_true")
    verification = parser.add_mutually_exclusive_group()
    verification.add_argument("--verifier", type=Path, help="Use a trained crop-and-geometry verifier.")
    verification.add_argument("--interior-evidence", action="store_true", help="Verify correspondences in card artwork.")
    parser.add_argument("--crop-landmarks", action="store_true", help="Rerank uncertain crops from local landmarks.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("This benchmark report already exists")
    if args.boards < 1:
        parser.error("Provide at least one board")
    if args.verifier and not (args.calibrated and args.centered):
        parser.error("The verifier requires the calibrated, centered pipeline")
    if args.interior_evidence and not args.calibrated:
        parser.error("Interior verification requires the calibrated pipeline")
    if args.crop_landmarks and not (args.centered and args.interior_evidence):
        parser.error("Crop landmarks require centered identification and interior verification")
    cv2.setNumThreads(1)
    records = split_prints()[args.split]
    seed = args.seed if args.seed is not None else (DEV_SEED if args.split == "dev" else TEST_SEED)
    report = benchmark(records, args.split, seed, args.boards, calibrated=args.calibrated, centered=args.centered,
                       verifier=args.verifier, interior_evidence=args.interior_evidence, crop_landmarks=args.crop_landmarks)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps({key: value for key, value in report.items() if key not in ("scenes", "code_sha256")}), flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
