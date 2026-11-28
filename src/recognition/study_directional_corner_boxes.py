"""Measure complete box assembly with oracle corner IDs and directions."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import pyarrow.parquet as parquet

from corner_annotations import corners
from evaluate_boards import assigned, iou
from train_public_corner_trial import RADIUS, SIZE


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / ".cache/hf-mtg-detection/data"
ANGLE_LIMIT = np.deg2rad(35)
NEXT = 2
IOU = .50
MIN_EDGE = .012
MIN_AREA = .00015


def labels(annotation):
    if isinstance(annotation, str):
        annotation = json.loads(annotation)
    positions = list(corners(annotation))
    if len(positions) % 4:
        raise ValueError("Expected four ordered corners per card")
    angles_and_ids = [(row["angle"], row["corner_id"]) if isinstance(row, dict)
                      else (row[3], row[4]) for row in annotation]
    ordered = np.asarray(angles_and_ids, dtype=np.float64).reshape(-1, 4, 2)
    if not np.isfinite(ordered).all() or not np.all(ordered[:, :, 1] == [0, 1, 2, 3]):
        raise ValueError("Invalid corner IDs or directions")
    groups = np.asarray(positions, dtype=np.float64).reshape(-1, 4, 3)
    xy = groups[:, :, :2]
    visible = groups[:, :, 2].astype(bool)
    delta = np.roll(xy, -1, axis=1) - xy
    residual = angle_distance(np.arctan2(delta[:, :, 1], delta[:, :, 0]), ordered[:, :, 0])
    return xy, visible, ordered[:, :, 0], residual


def angle_distance(a, b):
    return np.abs((a - b + np.pi) % (2 * np.pi) - np.pi)


def bbox(polygon):
    low, high = np.min(polygon, axis=0), np.max(polygon, axis=0)
    return (*low, *(high - low))


def assemble(points, ids, angles, *, size_floor=True):
    if len(points) < 4:
        return []
    delta = points[None, :, :] - points[:, None, :]
    errors = angle_distance(np.arctan2(delta[:, :, 1], delta[:, :, 0]), angles[:, None])
    length = np.linalg.norm(delta, axis=2)
    successors = (ids[:, None] + 1) % 4 == ids[None, :]
    successors &= (length >= MIN_EDGE) if size_floor else (length > 0)
    errors[~successors] = np.inf
    edges = [tuple(j for j in np.argsort(row, kind="stable")[:NEXT] if row[j] <= ANGLE_LIMIT)
             for row in errors]
    candidates = []
    for i in np.flatnonzero(ids == 0):
        for j in edges[i]:
            for k in edges[j]:
                for n in edges[k]:
                    if errors[n, i] > ANGLE_LIMIT:
                        continue
                    indices = (i, j, k, n)
                    polygon = np.float32(points[list(indices)])
                    if not cv2.isContourConvex(polygon) or (size_floor and cv2.contourArea(polygon) < MIN_AREA):
                        continue
                    score = errors[i, j] + errors[j, k] + errors[k, n] + errors[n, i]
                    candidates.append((score, indices, bbox(polygon)))
    selected, used = [], set()
    for _, indices, box in sorted(candidates):
        if used.isdisjoint(indices):
            used.update(indices)
            selected.append(box)
    return selected


def snap_to_proposals(gray, points):
    found = cv2.goodFeaturesToTrack(gray, maxCorners=220, qualityLevel=.012, minDistance=5)
    matched = np.zeros(len(points), dtype=bool)
    snapped = points.copy()
    if found is None or not len(points):
        return snapped, matched
    proposals = found.reshape(-1, 2) / SIZE
    distances = np.linalg.norm(points[:, None, :] - proposals[None, :, :], axis=2)
    eligible = np.argwhere(distances <= RADIUS / SIZE)
    used = set()
    for i, j in sorted(eligible, key=lambda edge: distances[tuple(edge)]):
        if not matched[i] and j not in used:
            matched[i] = True
            snapped[i] = proposals[j]
            used.add(j)
    return snapped, matched


def frames(shard, limit, offset):
    source = parquet.ParquetFile(shard)
    for batch in source.iter_batches(batch_size=4, columns=["image", "annotation"]):
        for row in batch.to_pylist():
            if offset:
                offset -= 1
                continue
            if not limit:
                return
            yield row
            limit -= 1


def report(shard, limit, offset):
    scenarios = {mode: {"boxes": 0, "matches": 0, "complete_inputs": 0, "ms": 0.}
                 for mode in ("oracle", "oracle_no_size_floor", "oracle_noise_10", "oracle_noise_25",
                              "snapped", "snapped_noise_10")}
    expected = partial = total_frames = total_angles = 0
    largest_label_error = 0.
    rng = np.random.default_rng(736451)
    for row in frames(shard, limit, offset):
        total_frames += 1
        xy, visible, angles, residual = labels(row["annotation"])
        complete = visible.all(axis=1)
        expected += int(complete.sum())
        partial += int((visible.any(axis=1) & ~complete).sum())
        if residual.size:
            total_angles += residual.size
            largest_label_error = max(largest_label_error, float(residual.max()))
        truth = [bbox(polygon) for polygon in xy[complete]]
        observed = xy[visible]
        ids = np.broadcast_to(np.arange(4), visible.shape)[visible]
        original_angles = angles[visible]
        noise = rng.standard_normal(len(original_angles))
        all_observed = np.ones(len(observed), dtype=bool)
        data = row["image"]
        if isinstance(data, dict):
            data = data["bytes"]
        decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if decoded is None:
            raise ValueError("Unable to decode a board image")
        gray = cv2.resize(decoded, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        snapped, kept = snap_to_proposals(gray, observed)
        available = np.zeros_like(visible)
        available[visible] = kept
        available_boxes = int(available.all(axis=1).sum())
        for key, bucket in scenarios.items():
            use_snapped = key.startswith("snapped")
            points, mask = (snapped, kept) if use_snapped else (observed, all_observed)
            magnitude = int(key.rsplit("_", 1)[1]) if "_noise_" in key else 0
            start = perf_counter()
            proposed = assemble(points[mask], ids[mask], (original_angles + noise * np.deg2rad(magnitude))[mask],
                                size_floor=key != "oracle_no_size_floor")
            bucket["ms"] += (perf_counter() - start) * 1000
            bucket["boxes"] += len(proposed)
            bucket["matches"] += len(assigned(truth, proposed, iou, IOU))
            bucket["complete_inputs"] += available_boxes if use_snapped else len(truth)
    for bucket in scenarios.values():
        bucket["mean_assembly_ms"] = round(bucket.pop("ms") / max(1, total_frames), 3)
    return {"shard": shard.name, "offset": offset, "frames": total_frames, "fully_visible": expected,
            "partially_visible": partial, "labels_checked": total_angles,
            "maximum_direction_error_degrees": float(np.rad2deg(largest_label_error)),
            "scenarios": scenarios,
            "scope": "Synthetic train-shard development only. All direction and corner IDs come from labels. "
                     "Snapped cases also give an oracle association to nearby OpenCV corner proposals."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shard", type=Path)
    parser.add_argument("--offset", type=int, default=100)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.offset < 0 or args.limit < 1:
        parser.error("Use a nonnegative offset and a positive limit")
    shard = args.shard or next(iter(sorted(DATA.glob("train-*.parquet"))), None)
    if shard is None or not shard.name.startswith("train-"):
        parser.error("A complete development train shard is required")
    cv2.setNumThreads(1)
    results = report(shard, args.limit, args.offset)
    payload = json.dumps(results, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    print(payload, end="")


if __name__ == "__main__":
    main()
