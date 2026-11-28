"""Fit and replay a card-identity-independent box verifier on local parquet fixtures."""

import argparse
from collections import defaultdict
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter

import cv2
import joblib
import numpy as np
import pyarrow.parquet as pq
from PIL import Image
from sklearn.ensemble import ExtraTreesRegressor
from threadpoolctl import threadpool_limits

from detect_cards import detect_cards
from evaluate_boards import assigned, iou
from geometry_board_locator import _encloses_two, _shape_features, geometry_proposals
from rotated_proposals import rotated_proposals
from study_directional_corner_boxes import bbox, labels


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / ".cache/hf-mtg-detection/data"
WORK = ROOT / ".cache/gated-box-transfer"
SPLITS = {
    "train": ((4, 21), (10, 57), (17, 93), (24, 129), (31, 165), (38, 42), (44, 78), (6, 115)),
    "dev": ((0, 55), (43, 70), (13, 105), (36, 141)),
    "test": ((7, 23), (10, 49), (12, 76), (13, 102), (4, 121), (11, 151)),
}
BATCH_SIZE = 8
PROPOSAL_LIMIT = 64
IOU = .50
METRICS = ("eligible", "partial", "matched", "matched_partial", "proposals", "unmatched")
CROP_WIDTH, CROP_HEIGHT, PADDING = 64, 90, 6
CONTENT = np.float32(((PADDING, PADDING), (PADDING + CROP_WIDTH - 1, PADDING),
                      (PADDING + CROP_WIDTH - 1, PADDING + CROP_HEIGHT - 1),
                      (PADDING, PADDING + CROP_HEIGHT - 1)))


def annotated_boxes(annotation):
    """Group the dataset's ordered corners by card and clip partial boxes."""
    points, visible, _, _ = labels(annotation)
    full, partial = [], []
    for quad, seen in zip(points, visible, strict=True):
        visible_count = np.count_nonzero(seen)
        if visible_count == 4:
            full.append(bbox(quad))
        elif visible_count:
            clipped = np.clip(quad, 0, 1)
            box = bbox(clipped)
            if min(box[2:]) > 0:
                partial.append(box)
    return full, partial


def source_rows(shard, offset):
    table = pq.ParquetFile(shard)
    rows = (row for batch in table.iter_batches(batch_size=2, columns=["id", "image", "annotation"],
                                               use_threads=False) for row in batch.to_pylist())
    for row in islice(rows, offset, offset + BATCH_SIZE):
        data = row["image"]["bytes"] if isinstance(row["image"], dict) else row["image"]
        pixels = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if pixels is None:
            raise ValueError(f"Could not decode board {row['id']} from {shard.name}")
        yield row["id"], Image.fromarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB)), annotated_boxes(row["annotation"])


def perimeter_features(rgb, proposal):
    """Measure an oriented inner border and the transitions across it."""
    gray = cv2.cvtColor(np.asarray(proposal["image"]), cv2.COLOR_RGB2GRAY)
    gray = cv2.resize(gray, (CROP_WIDTH, CROP_HEIGHT), interpolation=cv2.INTER_AREA) / 255
    features = []
    sides = (gray, gray[::-1], gray.T, gray.T[::-1])
    for inset in (0, 2, 4, 8):
        strip = [side[inset:inset + 3, side.shape[1] // 6:-side.shape[1] // 6] for side in sides]
        for summarize in (np.mean, np.std):
            features.extend(sorted(summarize(part) for part in strip))
        for limit in (.15, .32, .72):
            features.extend(sorted((part < limit).mean() for part in strip))
    row_change = np.abs(np.diff(gray[4:-4, 8:-8], axis=0)).mean(axis=1)
    col_change = np.abs(np.diff(gray[8:-8, 4:-4], axis=1)).mean(axis=0)
    for changes in (row_change, col_change):
        features.extend((np.mean(changes), *np.quantile(changes, (.5, .8, .95))))

    ring_values = np.zeros((6, 4), dtype=np.float32)
    if "quad" in proposal:
        transform = cv2.getPerspectiveTransform(np.float32(proposal["quad"]), CONTENT)
        ring = cv2.warpPerspective(rgb, transform, (CROP_WIDTH + 2 * PADDING, CROP_HEIGHT + 2 * PADDING),
                                   borderMode=cv2.BORDER_REPLICATE).astype(np.float32) / 255
        for k, side in enumerate((ring, ring[::-1], ring.transpose(1, 0, 2), ring.transpose(1, 0, 2)[::-1])):
            strip = side[1:12, side.shape[1] // 5:-side.shape[1] // 5]
            steps = np.abs(np.diff(strip, axis=0)).mean(axis=2)
            contrast = np.abs(strip[:4].mean(axis=0) - strip[6:].mean(axis=0)).mean(axis=1)
            power = steps.mean(axis=1)
            ring_values[:, k] = np.mean(contrast), np.median(contrast), np.mean(contrast > .08), power.max(), np.argmax(power) / 9, power.mean()
    x, y, w, h = proposal["bbox"]
    return np.r_[features, np.sort(ring_values, axis=1).ravel(),
                 sorted((x, y, 1 - x - w, 1 - y - h))].astype(np.float32)


def frame_proposals(frame):
    start = perf_counter()
    standard = [item for item in detect_cards(frame) if item["detected"]]
    standard_ms = (perf_counter() - start) * 1000
    rotated = rotated_proposals(frame, standard)
    rotated_ms = (perf_counter() - start) * 1000
    initial = standard + rotated
    more = geometry_proposals(frame, initial, limit=PROPOSAL_LIMIT, min_evidence=.39, extended=True)
    geometry_ms = (perf_counter() - start) * 1000
    rgb = np.asarray(frame)
    proposals = initial + more
    base_features = [_shape_features(item) for item in proposals]
    features = [np.r_[np.float32((i < len(standard), i < len(initial))),
                      perimeter_features(rgb, item), base] for i, (item, base) in enumerate(zip(proposals, base_features))]
    timings = {"standard_ms": standard_ms, "rotated_ms": rotated_ms, "proposal_ms": geometry_ms,
               "feature_ms": (perf_counter() - start) * 1000}
    bounds = [item["bbox"] for item in proposals]
    return bounds, base_features, features, (len(standard), len(initial)), timings


def default(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Unexpected JSON type {type(value)!r}")


def write_json(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, default=default)
        stream.write("\n")


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepared_path(partition, batch):
    return WORK / f"{partition}-{batch:02d}.joblib"


def prepare_batch(worker, partition, batch):
    shard_number, offset = SPLITS[partition][batch]
    source = "test" if partition == "test" else "train"
    shard, = DATA.glob(f"{source}-{shard_number:05d}-*.parquet")
    path = prepared_path(partition, batch)
    if not worker:
        if path.exists():
            return
        subprocess.run([sys.executable, __file__, "prepare", partition, "--batch", str(batch), "--worker"],
                       cwd=ROOT, timeout=60, check=True)
        return
    if path.exists():
        raise FileExistsError(path)
    rows = []
    for identifier, frame, (full, partial) in source_rows(shard, offset):
        boxes, base, features, splits, timings = frame_proposals(frame)
        rows.append({"id": identifier, "full": full, "partial": partial, "boxes": boxes,
                     "base_features": base, "features": features, "splits": splits, **timings})
        print(f"{partition} {batch} {identifier}: {len(full)} fully visible, {len(partial)} partial, "
              f"{len(boxes)} proposals, {timings['feature_ms']:.0f} ms", flush=True)
    if len(rows) != BATCH_SIZE:
        raise ValueError(f"Incomplete batch from {shard.name} at row {offset}")
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"shard": shard.name, "offset": offset, "rows": rows}, path, compress=3)


def collections(partition):
    return [joblib.load(prepared_path(partition, batch)) for batch in range(len(SPLITS[partition]))]


def quality_targets(row):
    for box in row["boxes"]:
        complete = max((iou(box, truth) for truth in row["full"]), default=0.)
        partial = max((iou(box, truth) for truth in row["partial"]), default=0.)
        yield max(complete, .70 * partial)


def fit_model(worker):
    model_path = WORK / "verifier.joblib"
    if not worker:
        subprocess.run([sys.executable, __file__, "fit", "train", "--worker"], cwd=ROOT, timeout=60, check=True)
        return
    if model_path.exists():
        raise FileExistsError(model_path)
    frames = [row for batch in collections("train") for row in batch["rows"]]
    x = np.asarray([feature for row in frames for feature in row["features"]], dtype=np.float32)
    y = np.asarray([target for row in frames for target in quality_targets(row)], dtype=np.float32)
    start = perf_counter()
    model = ExtraTreesRegressor(n_estimators=72, max_features=.58, max_depth=17, min_samples_leaf=3,
                                n_jobs=1, random_state=22699)
    model.fit(x, y, sample_weight=1 + 3 * y ** 2)
    joblib.dump({"model": model, "boards": len(frames), "proposals": len(x),
                 "fit_seconds": round(perf_counter() - start, 3)}, model_path, compress=3)
    print(f"Fit {len(x)} proposals across {len(frames)} training boards", flush=True)


def box_counts(row, boxes):
    full = row["full"]
    partial = row["partial"]
    indices = list(range(len(boxes)))
    compare = lambda truth, index: iou(truth, boxes[index])
    complete_matches = assigned(full, indices, compare, IOU)
    used = {index for _, index in complete_matches}
    partial_matches = assigned(partial, [i for i in indices if i not in used], compare, IOU)
    return {"eligible": len(full), "partial": len(partial), "matched": len(used),
            "matched_partial": len(partial_matches), "proposals": len(boxes),
            "unmatched": len(boxes) - len(used) - len(partial_matches)}


def accept_boxes(candidates, qualities, threshold, suppression):
    accepted = []
    for i in np.argsort(-qualities, kind="stable"):
        if qualities[i] < threshold:
            break
        box = candidates[i]
        if any(iou(box, existing["bbox"]) > suppression for existing in accepted):
            continue
        if not _encloses_two(box, accepted):
            accepted.append({"bbox": box})
    return [item["bbox"] for item in accepted]


def summaries(rows):
    totals = {key: sum(row[key] for row in rows) for key in METRICS}
    totals["median_ms"] = round(median(row["ms"] for row in rows), 3)
    totals["p95_ms"] = round(float(np.quantile([row["ms"] for row in rows], .95)), 3)
    return totals


def calibration_score(totals, budget):
    return (totals["unmatched"] <= budget, totals["matched"], -totals["unmatched"], totals["matched_partial"])


def evaluate(partition, worker):
    if not worker:
        subprocess.run([sys.executable, __file__, "evaluate", partition, "--worker"],
                       cwd=ROOT, timeout=60, check=True)
        return
    report_path = WORK / f"{partition}-report.json"
    if report_path.exists():
        raise FileExistsError(report_path)
    candidate_path = WORK / "verifier.joblib"
    previous_path = ROOT / ".cache/geometry-reference-free.pkl"
    candidate = joblib.load(candidate_path)
    previous = joblib.load(previous_path)
    signature = {"model_sha256": fingerprint(candidate_path), "baseline_sha256": fingerprint(previous_path),
                 "evaluator_sha256": fingerprint(Path(__file__))}
    if partition == "test":
        validation = json.loads((WORK / "dev-report.json").read_text(encoding="utf-8"))
        if validation["signature"] != signature:
            raise ValueError("Model or evaluator changed after development selection")
        policies = {name: [rule] for name, rule in validation["selected"].items()}
    else:
        grid = [(float(t), nms) for t in np.linspace(.22, .82, 16) for nms in (.30, .42, .54)]
        policies = {"previous": grid, "candidate": grid}

    batches = collections(partition)
    breakdown = defaultdict(list)
    potential = defaultdict(list)
    for batch in batches:
        for row in batch["rows"]:
            boxes = row["boxes"]
            if boxes:
                start = perf_counter()
                old = previous.predict(np.asarray(row["base_features"], dtype=np.float32))
                old_ms = row["proposal_ms"] + (perf_counter() - start) * 1000
                start = perf_counter()
                new = candidate["model"].predict(np.asarray(row["features"], dtype=np.float32))
                new_ms = row["feature_ms"] + (perf_counter() - start) * 1000
            else:
                old = new = np.empty(0)
                old_ms, new_ms = row["proposal_ms"], row["feature_ms"]
            outputs = {"standard": (boxes[:row["splits"][0]], row["standard_ms"]),
                       "rotated": (boxes[:row["splits"][1]], row["rotated_ms"])}
            for name, (bounds, elapsed) in outputs.items():
                breakdown[name].append({"id": row["id"], "ms": elapsed, **box_counts(row, bounds)})
            for name, values, elapsed in (("previous", old, old_ms), ("candidate", new, new_ms)):
                for threshold, suppression in policies[name]:
                    start = perf_counter()
                    retained = accept_boxes(boxes, values, threshold, suppression)
                    duration = elapsed + (perf_counter() - start) * 1000
                    potential[(name, threshold, suppression)].append({"id": row["id"], "ms": duration,
                                                                      **box_counts(row, retained)})
            breakdown["raw"].append({"id": row["id"], "ms": row["proposal_ms"], **box_counts(row, boxes)})

    totals = {name: summaries(rows) for name, rows in breakdown.items()}
    budget = totals["rotated"]["unmatched"]
    selected = {}
    for name in policies:
        ladder = [(key, summaries(rows)) for key, rows in potential.items() if key[0] == name]
        preferred, metrics = max(ladder, key=lambda entry: calibration_score(entry[1], budget))
        selected[name] = list(preferred[1:])
        totals[name] = metrics
        breakdown[name] = potential[preferred]
    result = {"partition": partition, "frames": len(breakdown["standard"]), "one_to_one_iou_above": IOU,
              "source": "gabraken/mtg-detection, synthetic board images with groups of four normalized corners",
              "scope": "The primary metric counts only cards with four visible corners. A second greedy assignment "
                       "labels remaining boxes that overlap annotated partial cards with at least one visible corner. "
                       "Some unmatched boxes can contain rendered cards whose corners are all hidden or off-frame.",
              "arms": totals, "calibration_rule": "Maximize fully visible matches within rotated baseline unmatched box budget, "
                                                "then minimize unmatched and maximize partial matches.",
              "selected": selected, "signature": signature, "training": {k: v for k, v in candidate.items() if k != "model"},
              "shards": [{"file": batch["shard"], "offset": batch["offset"], "count": len(batch["rows"])} for batch in batches],
              "boards": breakdown}
    write_json(report_path, result)
    print(json.dumps({k: v for k, v in result.items() if k != "boards"}, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "fit", "evaluate"))
    parser.add_argument("partition", choices=SPLITS)
    parser.add_argument("--batch", type=int)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    if args.operation == "prepare":
        count = len(SPLITS[args.partition])
        batches = range(count) if args.batch is None else (args.batch,)
        if any(not 0 <= i < count for i in batches):
            parser.error(f"Batch index must be between 0 and {count - 1}")
        if args.worker and len(batches) != 1:
            parser.error("A worker prepares exactly one batch")
        for batch in batches:
            if args.partition == "test" and not (WORK / "dev-report.json").exists():
                parser.error("Select a version on development before opening the test shards")
            try:
                prepare_batch(args.worker, args.partition, batch)
            except subprocess.TimeoutExpired:
                print(f"Preparation for {args.partition} batch {batch} reached 60 seconds and was skipped",
                      file=sys.stderr, flush=True)
    elif args.operation == "fit" and args.partition == "train":
        fit_model(args.worker)
    elif args.operation == "evaluate" and args.partition != "train":
        evaluate(args.partition, args.worker)
    else:
        parser.error("Fit on train and evaluate on dev or test")


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
