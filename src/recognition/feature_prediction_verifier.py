"""Learn to reject poorly supported reference-guided boxes off the frozen split."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from art_match import ROOT
from evaluate_boards import iou
from feature_board_locator import FeatureBoardLocator
from joint_scanner_trial import PROFILES, render_trial_frame
from robust_joint_identity import CENTERED_WEIGHTS, PartIdentityIndex
from train_board_detector import split_prints, visible_boxes


WORK = ROOT / ".cache/feature-scanner-verify"
MODE_SEEDS = (169101, 281361, 408503, 544019)


def image_features(frame):
    gray = cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2GRAY)
    low, high = np.percentile(gray, (7, 93))
    contrast = np.clip((gray.astype(np.float32) - low) * (255 / max(24., high - low)), 0, 255).astype(np.uint8)
    edges = cv2.Canny(cv2.GaussianBlur(contrast, (3, 3), .65), 30, 95)
    return cv2.distanceTransform(255 - edges, cv2.DIST_L2, 3)


def boundary_evidence(quad, distances):
    height, width = distances.shape
    total = []
    for start, end in zip(quad, np.roll(quad, -1, axis=0)):
        points = np.rint(np.linspace(start, end, 24)).astype(np.int32)
        x, y = points.T
        visible = (x >= 0) & (x < width) & (y >= 0) & (y < height)
        if not np.any(visible):
            total.append(0.)
            continue
        allowance = max(2., np.linalg.norm(start - end) * .04)
        total.append(float(np.mean(distances[y[visible], x[visible]] < allowance)))
    return float(np.mean(total)), float(np.sort(total)[-2:].mean())


def candidate_features(candidate, distances, index, crop_scores=None):
    if crop_scores is None:
        crop_scores = index.features(candidate["image"])
    names = np.asarray(index.names, dtype=object)
    agree = names == candidate["name"]
    disagree = ~agree
    best_index = np.argmax(crop_scores[agree] @ (.52, .18, .30))
    selected = crop_scores[agree][best_index]
    rivals = crop_scores[disagree]
    margin = selected - rivals.max(axis=0) if len(rivals) else selected
    quad = candidate["quad"]
    edge_vectors = np.roll(quad, -1, axis=0) - quad
    lengths = np.linalg.norm(edge_vectors, axis=1)
    aspect = (lengths[0] + lengths[2]) / max(1., lengths[1] + lengths[3])
    balance = float(np.max(lengths / np.maximum(1., np.roll(lengths, 2))))
    vectors = edge_vectors / lengths[:, None]
    angle = np.abs(np.einsum("ij,ij->i", vectors, np.roll(vectors, -1, axis=0)))
    boundary = boundary_evidence(quad, distances)
    return [float(value) for value in (candidate["appearance"], np.log1p(candidate["support"]),
            selected[0], selected[1], selected[2], margin[0], margin[1], margin[2],
            abs(aspect - .714), balance, angle.mean(), angle.max(), *boundary)]


def collect(records, batch, boards):
    seed = MODE_SEEDS[batch]
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(records))
    catalog = [records[i] for i in order[:10]]
    names = {record[1] for record in catalog}
    negatives = [records[i] for i in order[10:] if records[i][1] not in names][:10]
    index = PartIdentityIndex(catalog, centered=True)
    locator = FeatureBoardLocator(catalog, appearance_floor=.54, suppress_nested_names=True)
    results = []
    for i in range(boards):
        source = catalog + negatives if i % 3 != 0 else catalog
        frame, cards, quads, _, _ = render_trial_frame(source, seed + i, PROFILES[i % len(PROFILES)])
        eligible = visible_boxes(quads, frame.size, with_indices=True)
        possible = [(cards[j][1], box) for j, box in eligible]
        assigned = set()
        distances = image_features(frame)
        for proposal in locator.locate(frame):
            features = candidate_features(proposal, distances, index)
            choices = [(iou(proposal["bbox"], box), j) for j, (name, box) in enumerate(possible)
                       if j not in assigned and name == proposal["name"]]
            overlap, j = max(choices, default=(0., -1))
            right = bool(overlap > .5)
            if right:
                assigned.add(j)
            results.append({"features": features, "label": right, "seed": seed + i})
        print(f"Train calibration board {i + 1}/{boards}: {len(assigned)} clean-reference matches", flush=True)
    return {"batch": batch, "seed": seed, "boards": boards, "catalog_printings": len(catalog), "rows": results}


def fit(training, calibration):
    data = [row for batch in training for row in batch["rows"]]
    x = np.asarray([row["features"] for row in data])
    y = np.asarray([row["label"] for row in data])
    if np.count_nonzero(~y) < 4:
        raise ValueError("Collect more false examples before fitting")
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(C=1.0, class_weight="balanced", max_iter=500).fit(scaler.transform(x), y)
    hold = [row for batch in calibration for row in batch["rows"] if row["features"][0] >= .62]
    actual = np.asarray([row["label"] for row in hold], dtype=bool)
    scores = model.decision_function(scaler.transform([row["features"] for row in hold]))
    # Calibrate to retain every known correct proposal in the independent
    # calibration batches. A margin below the weakest true score allows slack.
    threshold = min(float(scores[actual].min()) - .15, 0.)
    return {"input_size": x.shape[1], "train_examples": len(x), "train_negatives": int(np.count_nonzero(~y)),
            "calibration_examples": len(hold), "calibration_negatives": int(np.count_nonzero(~actual)),
            "calibration_rejected_negatives": int(np.count_nonzero((scores < threshold) & ~actual)),
            "threshold": threshold, "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
            "weights": model.coef_[0].tolist(), "bias": float(model.intercept_[0])}


class VerifiedFeatureLocator:
    """Require consistency between the board transform and its actual crop."""

    def __init__(self, records, model):
        self.source = FeatureBoardLocator(records, appearance_floor=.62, suppress_nested_names=True)
        self.index = PartIdentityIndex(records, centered=True)
        self.weights = np.asarray(model["weights"])
        self.mean = np.asarray(model["mean"])
        self.scale = np.asarray(model["scale"])
        self.bias = model["bias"]
        self.threshold = model["threshold"]

    def locate(self, frame):
        predictions = self.source.locate(frame)
        if not predictions:
            return []
        distances = image_features(frame)
        confirmed = []
        for item in predictions:
            crop_scores = self.index.features(item["image"])
            geometry = candidate_features(item, distances, self.index, crop_scores)
            values = (geometry - self.mean) / self.scale
            if float(values @ self.weights + self.bias) < self.threshold:
                continue
            item["blind_names"] = self.index._rank(crop_scores @ CENTERED_WEIGHTS, 5)
            confirmed.append(item)
        return confirmed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=int, choices=range(len(MODE_SEEDS)))
    parser.add_argument("--boards", type=int, default=12)
    parser.add_argument("--train", nargs="+", type=int, default=(0, 1))
    parser.add_argument("--calibration", nargs="+", type=int, default=(2, 3))
    parser.add_argument("--work", type=Path, default=WORK)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    args.work.mkdir(parents=True, exist_ok=True)
    if args.collect is not None:
        path = args.work / f"batch-{args.collect}.json"
        if path.exists():
            parser.error("A batch with that seed already exists")
        result = collect(split_prints()["train"], args.collect, args.boards)
    else:
        if set(args.train).intersection(args.calibration):
            parser.error("Calibration batches must be separate from training")
        path = args.work / "model.json"
        if path.exists():
            parser.error("The verifier version already exists")
        batches = {i: json.loads((args.work / f"batch-{i}.json").read_text(encoding="utf8"))
                   for i in (*args.train, *args.calibration)}
        result = fit([batches[i] for i in args.train], [batches[i] for i in args.calibration])
    serialized = json.dumps(result, indent=2)
    with path.open("x", encoding="utf8") as stream:
        stream.write(serialized + "\n")
    print(f"Wrote {path}", flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
