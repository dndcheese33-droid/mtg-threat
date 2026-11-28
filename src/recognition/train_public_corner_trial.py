"""Evaluate a small corner verifier on locally downloaded MTG detection shards."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

import cv2
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import average_precision_score
from threadpoolctl import threadpool_limits

from corner_annotations import corners


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / ".cache/hf-mtg-detection"
OUTPUT = ROOT / ".cache/hf-corner-trial-v1"
SIZE = 512
RADIUS = 7


def shards(folder):
    groups = {"train": [], "test": []}
    for path in sorted(folder.rglob("*.parquet")):
        label = path.relative_to(folder).as_posix().lower()
        for split in groups:
            if split in label:
                groups[split].append(path)
                break
    return groups


def images(paths, limit, skip=0):
    import pyarrow.parquet as parquet

    delivered = 0
    for path in paths:
        table = parquet.ParquetFile(path)
        for batch in table.iter_batches(batch_size=4, columns=["image", "annotation"]):
            for row in batch.to_pylist():
                if skip:
                    skip -= 1
                    continue
                data = row["image"]
                if isinstance(data, dict):
                    data = data.get("bytes")
                if not isinstance(data, bytes):
                    raise ValueError(f"Expected embedded image bytes in {path.name}")
                gray = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
                if gray is None:
                    raise ValueError(f"Undecodable image in {path.name}")
                gray = cv2.resize(gray, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
                truth = np.float32([[x * SIZE, y * SIZE] for x, y, visible in corners(row["annotation"])
                                   if visible]).reshape(-1, 2)
                yield gray, truth
                delivered += 1
                if delivered >= limit:
                    return


def proposal_features(gray, truth):
    corners = cv2.goodFeaturesToTrack(gray, maxCorners=220, qualityLevel=.012, minDistance=5)
    points = corners.reshape(-1, 2) if corners is not None else np.empty((0, 2))
    if not len(points) or not len(truth):
        return None
    distance = np.linalg.norm(points[:, None] - truth[None], axis=2)
    matched = distance.min(axis=1) <= RADIUS
    # Contrast-invariant local patches at two radii. They capture different
    # sleeve widths without fitting any shape to the photos in production.
    features = []
    for radius in (8, 16):
        rows = []
        for x, y in points:
            patch = cv2.getRectSubPix(gray, (radius * 2 + 1, radius * 2 + 1), (float(x), float(y)))
            vector = cv2.resize(patch, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
            rows.append((vector - vector.mean()) / max(vector.std(), 4))
        features.append(np.array(rows))
    return np.concatenate(features, axis=1), matched, distance


def train_and_evaluate(folder, development, method, test_offset, train_limit=100, growth=False):
    cv2.setNumThreads(1)
    groups = shards(folder)
    train_x, train_y = [], []
    training_shards = groups["train"][1:] if growth else groups["train"]
    for image, truth in images(training_shards, train_limit):
        result = proposal_features(image, truth)
        if result is not None:
            x, y, _ = result
            if growth:
                # Keep every annotated positive and a bounded mixture of the
                # strongest and broadly sampled negative corner proposals.
                negatives = np.flatnonzero(~y)
                hard = negatives[:24]
                remaining = negatives[24:]
                other = remaining[np.linspace(0, len(remaining) - 1, min(len(remaining), 24), dtype=int)]
                chosen = np.r_[np.flatnonzero(y), hard, other]
                x, y = x[chosen], y[chosen]
            train_x.extend(x)
            train_y.extend(y)
    if method == "extra-trees":
        model = ExtraTreesClassifier(n_estimators=36, max_depth=12, min_samples_leaf=5,
                                     class_weight="balanced", random_state=1211, n_jobs=1)
    else:
        model = LogisticRegression(class_weight="balanced", max_iter=180, random_state=1211)
    model.fit(train_x, train_y)
    expected = reachable = kept = proposed = 0
    budgets = {limit: {"visible_corners_reached": 0, "proposals": 0} for limit in (8, 16, 24, 32)}
    labels, scores = [], []
    validation = groups["train"] if development else groups["test"]
    for image, truth in images(validation, 50, skip=100 if development else test_offset):
        result = proposal_features(image, truth)
        expected += len(truth)
        if result is None:
            continue
        x, y, distances = result
        probabilities = model.predict_proba(x)[:, 1]
        reachable += int(np.count_nonzero((distances <= RADIUS).any(axis=0)))
        kept += int(np.count_nonzero((distances[probabilities >= .5] <= RADIUS).any(axis=0)))
        proposed += len(probabilities)
        ordered = np.argsort(-probabilities, kind="stable")
        for limit, bucket in budgets.items():
            selected = ordered[:limit]
            bucket["proposals"] += len(selected)
            bucket["visible_corners_reached"] += int(np.count_nonzero((distances[selected] <= RADIUS).any(axis=0)))
        labels.extend(y)
        scores.extend(probabilities)
    report = {"model": method, "split": "development" if development else "test",
              "requested_training_boards": train_limit,
              "train_proposals": len(train_y), "test_proposals": proposed, "test_visible_corners": expected,
              "test_reachable_corners": reachable, "test_kept_corners_at_half": kept,
              "proposal_budgets": budgets,
              "proposal_average_precision": float(average_precision_score(labels, scores)),
              "scope": "Offline corner proposals. This does not measure complete card boxes or card identity."}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    report_name = report_filename(development, method, test_offset, train_limit, growth)
    with (OUTPUT / report_name).open("x", encoding="utf8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2), flush=True)


def report_filename(development, model, offset, train_limit=100, growth=False):
    if growth:
        split = "dev" if development else "test"
        return f"growth-{split}-{model}-{train_limit}-offset-{offset}.json"
    if development:
        return f"dev-budget-{model}.json"
    if model == "logistic" and offset == 0:
        return "report.json"
    return f"test-{model}-offset-{offset}.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=INPUT)
    parser.add_argument("--watch-hours", type=float, default=0)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--model", choices=("logistic", "extra-trees"), default="logistic")
    parser.add_argument("--test-offset", type=int, default=0)
    parser.add_argument("--grow", action="store_true", help="Reserve the first train shard intact for validation.")
    parser.add_argument("--train-limit", type=int, default=100)
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    if args.worker:
        with threadpool_limits(limits=1):
            train_and_evaluate(args.input, args.development, args.model, args.test_offset, args.train_limit, args.grow)
        return
    name = report_filename(args.development, args.model, args.test_offset, args.train_limit, args.grow)
    if (OUTPUT / name).exists():
        raise SystemExit("The frozen corner report already exists")
    deadline = monotonic() + 3600 * args.watch_hours
    print(f"Waiting for train and test parquet shards in {args.input}", flush=True)
    while True:
        available = shards(args.input)
        if len(available["train"]) >= (2 if args.grow else 1) and (args.development or available["test"]):
            break
        if monotonic() >= deadline:
            raise SystemExit("No complete train/test shard pair found")
        sleep(min(30, max(0, deadline - monotonic())))
    try:
        command = [sys.executable, __file__, "--input", str(args.input), "--worker", "--model", args.model]
        command.extend(("--test-offset", str(args.test_offset)))
        command.extend(("--train-limit", str(args.train_limit)))
        if args.grow:
            command.append("--grow")
        if args.development:
            command.append("--development")
        subprocess.run(command, timeout=60, check=True)
    except subprocess.TimeoutExpired:
        with (ROOT / "docs/BLOCKERS.md").open("a", encoding="utf8") as log:
            log.write(f"\n- Gated dataset corner trial ({name}) reached 60 seconds and was skipped.\n")
        raise SystemExit(124)


if __name__ == "__main__":
    main()
