"""Fit and export a compact board-box verifier for the browser."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from benchmark_board_photo_boxes import normalized_labels, quad_overlap
from evaluate_boards import iou


FAMILIES = ("gray-raw", "gray-close", "gray-wide", "dark", "color", "line")


def features(proposals):
    boxes = np.asarray([proposal["bounds"] for proposal in proposals])
    x, y, width, height = boxes.T
    areas = width * height
    proximity = np.minimum.reduce((x, y, 1 - x - width, 1 - y - height))
    lo, hi = boxes[:, :2], boxes[:, :2] + boxes[:, 2:]
    intersections = np.maximum(0, np.minimum(hi[:, None], hi[None, :]) -
                               np.maximum(lo[:, None], lo[None, :])).prod(axis=2)
    overlap = intersections / np.maximum(1e-9, areas[:, None] + areas[None, :] - intersections)
    branches = [json.loads(proposal["branch"]) for proposal in proposals]
    indicators = np.float32([[item["family"] == f for f in FAMILIES] for item in branches])
    count = (overlap > .64) @ indicators
    shapes = []
    for box, proposal, branch in zip(boxes, proposals, branches, strict=True):
        quad = np.asarray(proposal["quad"])
        sides = (quad - np.roll(quad, -1, axis=0)) / box[2:]
        lengths = np.linalg.norm(sides, axis=1)
        dots = (sides * np.roll(sides, -1, axis=0)).sum(axis=1) / (lengths * np.roll(lengths, -1))
        shapes.append((branch["rank"], branch["aspect"], branch["fill"], *sorted(np.abs(dots)), *branch["details"]))
    return np.column_stack((np.log(areas), proximity, np.asarray(shapes), indicators, np.log1p(count),
                            (count > 0).sum(axis=1), np.log1p(count.sum(axis=1))))


def examples(boards):
    vectors, targets = [], []
    for board in boards:
        proposals = board["proposals"]
        if not proposals:
            continue
        labels = normalized_labels(board["photo"], "complete")
        vectors.extend(features(proposals))
        for proposal in proposals:
            value = max((iou(proposal["bounds"], label["bounds"]) for label in labels), default=0.)
            if value > .38:
                value *= .65 + .35 * max(quad_overlap(label, proposal) for label in labels)
            targets.append(value)
    return np.asarray(vectors), np.asarray(targets)


def export(x, y):
    scaler = StandardScaler().fit(x)
    logistic = LogisticRegression(C=.16, class_weight="balanced", max_iter=125, random_state=307)
    logistic.fit(scaler.transform(x), y > .47)
    weights = logistic.coef_[0] / scaler.scale_
    bias = logistic.intercept_[0] - weights @ scaler.mean_
    forest = ExtraTreesRegressor(n_estimators=36, min_samples_leaf=7, max_depth=9, max_features=.75,
                                 random_state=322, n_jobs=1)
    forest.fit(x, y, sample_weight=1 + 6 * y ** 2)
    trees = []
    for estimator in forest.estimators_:
        tree = estimator.tree_
        nodes = []
        for feature, cutoff, left, right, values in zip(tree.feature, tree.threshold, tree.children_left,
                                                         tree.children_right, tree.value, strict=True):
            if feature < 0:
                nodes.append(round(float(values.ravel()[0]), 7))
            else:
                nodes.append([int(feature), round(float(cutoff), 8), int(left), int(right)])
        trees.append(nodes)
    return {"logistic": [round(float(bias), 9), *weights.round(9).tolist()], "trees": trees}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training", nargs="+", type=Path, help="Cached gated-shard browser proposals.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("The model export already exists")
    if not args.worker:
        try:
            subprocess.run([sys.executable, __file__, *sys.argv[1:], "--worker"], timeout=60, check=True)
        except subprocess.TimeoutExpired:
            raise SystemExit("Board-box verifier fitting reached 60 seconds and was skipped")
        return
    start = perf_counter()
    data = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(args.training)]
    if any(not entry["shard"].startswith("train-") for entry in data):
        parser.error("Only dataset training shards may be used for fitting")
    boards = [row for entry in data for row in entry["rows"]]
    x, y = examples(boards)
    with threadpool_limits(limits=1):
        model = export(x, y)
    model["source"] = [{"shard": entry["shard"], "offset": entry["offset"], "boards": len(entry["rows"]),
                        "proposal_sha256": sha256(path.read_bytes()).hexdigest()}
                       for path, entry in zip(sorted(args.training), data, strict=True)]
    payload = json.dumps(model, separators=(",", ":"))
    with args.out.open("x", encoding="utf-8", newline="\n") as out:
        out.write("window.MTG_BOARD_BOX_VERIFIER = " + payload + ";\n")
    print(f"Fit {len(x)} proposals on {len(boards)} boards in {perf_counter() - start:.2f} s. "
          f"Model asset has {args.out.stat().st_size} bytes.")


if __name__ == "__main__":
    main()
