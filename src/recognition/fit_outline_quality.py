"""Fit and evaluate a small ranker for cached browser card-outline proposals."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from scipy.special import expit

from board_quad_metrics import archive_boards, assigned, eligible
from board_quad_recovery import border_scores, polygon_iou


MODES = ("sleeve-edges", "edge-widest", "edge-overlap")
FEATURES = (
    "source_score", "primary", "tile", "fragment", "plane", "overlap_fit", "visible_corners",
    "edge_min", "edge_low", "edge_high", "edge_max", "dark_border",
    "area_log_relative", "aspect", "skew", "best_stronger_iou", "sibling_cover",
)
HALF_BUDGET = .5
CUTS = np.arange(5, 101) / 100


@dataclass
class Frame:
    name: str
    mode: str
    category: str
    split: str
    features: np.ndarray
    ious: np.ndarray
    corner_rms: np.ndarray
    corner_max: np.ndarray
    occluded: np.ndarray
    nonblack: np.ndarray


def luminance_samples(gray, points):
    x, y = np.floor(points + .5).astype(int).transpose(-1, *range(points.ndim - 1))
    return gray[y.clip(0, gray.shape[0] - 1), x.clip(0, gray.shape[1] - 1)]


def proposal_features(boxes, quads, evidence):
    if not boxes:
        return np.empty((0, len(FEATURES)))
    scores = np.array([box["score"] for box in boxes])
    sources = [box.get("source", "") for box in boxes]
    primary = np.array([not source for source in sources])
    centers = quads.mean(axis=1)
    areas = np.array([cv2.contourArea(quad) for quad in quads])
    sides = np.roll(quads, -1, axis=1) - quads
    length = np.linalg.norm(sides, axis=-1)
    unit = sides / np.maximum(length[..., None], 1e-5)
    axes = (length[:, :2] + length[:, 2:]) * .5
    aspect = (axes.min(axis=1) / np.maximum(1e-5, axes.max(axis=1)))
    skew = np.abs((unit * np.roll(unit, -1, axis=1)).sum(axis=-1)).max(axis=1)
    edge = np.sort(border_scores(quads, evidence), axis=1)
    perimeter = quads[:, :, None] + sides[:, :, None] * np.linspace(.18, .82, 7)[None, None, :, None]
    inset = np.array([.02, .05, .08, .11])[None, None, None, :, None]
    samples = perimeter[..., None, :] * (1 - inset) + centers[:, None, None, None, :] * inset
    shade = luminance_samples(evidence[0], samples).astype(float)
    dark = np.clip((105 - np.sort(shade, axis=2)[:, :, 4, :].min(axis=-1)) / 88, 0, 1).mean(axis=1)

    stronger = np.zeros(len(boxes))
    cover = np.zeros(len(boxes))
    expected = np.zeros(len(boxes))
    for i, quad in enumerate(quads):
        anchors = np.flatnonzero(primary & (scores >= .62) & (np.arange(len(boxes)) != i))
        near = np.linalg.norm(centers[anchors] - centers[i], axis=1).argsort()
        ref = areas[anchors[near[:5]]]
        expected[i] = np.log(max(areas[i], 1.) / max(np.median(ref), 1.)) if len(ref) else 0.
        for j, other in enumerate(quads):
            if i == j or (scores[j] <= scores[i] and not (primary[j] and not primary[i])):
                continue
            overlap = polygon_iou(quad, other)
            stronger[i] = max(stronger[i], overlap)
            if 0 < areas[i] <= areas[j]:
                contained = overlap * (areas[i] + areas[j]) / ((1 + overlap) * areas[i])
                cover[i] = max(cover[i], contained)

    return np.column_stack((
        scores, primary, ["tile" in s or s == "tile-hint" for s in sources],
        [s == "edge-fragments" for s in sources], [s == "plane-recovery" for s in sources],
        [s == "overlap-fit" for s in sources],
        [sum(v >= .5 for v in b.get("corner_visibility", [1] * 4)) / 4 for b in boxes],
        edge, dark, expected, aspect, skew, stronger, cover,
    ))


def match_geometry(labels, quads):
    truth = np.asarray([label["quad"] for label in labels], dtype=np.float32).reshape(-1, 4, 2)
    differences = np.roll(truth, -1, axis=1) - truth
    lengths = np.linalg.norm(differences, axis=-1)
    short = np.maximum(1, np.min((lengths[:, :2] + lengths[:, 2:]) * .5, axis=1))
    orderings = [np.roll(q, i, axis=1) for q in (quads, quads[:, ::-1]) for i in range(4)]
    choices = np.linalg.norm(truth[:, None, None] - np.stack(orderings)[None], axis=-1)
    rms = np.sqrt(np.mean(choices**2, axis=-1))
    maximum = choices.max(axis=-1)
    index = np.lexsort((maximum, rms), axis=1)[:, :1]
    closest_rms = np.take_along_axis(rms, index, axis=1)[:, 0] / short[:, None]
    closest_max = np.take_along_axis(maximum, index, axis=1)[:, 0] / short[:, None]
    separated = np.linalg.norm(truth.mean(axis=1)[:, None] - quads.mean(axis=1)[None], axis=-1) > .65 * short[:, None]
    closest_rms[separated] = np.inf
    iou = np.array([[polygon_iou(label, quad) for quad in quads] for label in truth]).reshape(len(labels), len(quads))
    return iou, closest_rms, closest_max


def fixture_split(manifest, split):
    return [{**frame, "file": manifest.parent / frame["file"]}
            for frame in json.loads(manifest.read_text(encoding="utf-8"))["frames"] if frame["split"] == split]


def load_replays(fixtures, replays):
    frames = {frame["id"]: frame for frame in fixtures}
    rows = {}
    for replay in replays:
        with replay.open(encoding="utf-8") as journal:
            for line in journal:
                if not line.endswith("\n"):
                    # The active benchmark may still be writing this row.
                    continue
                row = json.loads(line)
                if row["mode"] in MODES and row["frame"] in frames:
                    rows[row["frame"], row["mode"]] = row

    for name in sorted({key[0] for key in rows}):
        frame = frames[name]
        gray = cv2.imread(str(frame["file"]), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f"Cannot read fixture {frame['file']}")
        smooth = cv2.GaussianBlur(gray, (3, 3), .55)
        # Quantized derivatives avoid multiple float images in memory while a
        # browser replay is running. Sobel samples differ by at most .5.
        evidence = (smooth, cv2.Sobel(smooth, cv2.CV_16S, 1, 0, ksize=3, scale=.25),
                    cv2.Sobel(smooth, cv2.CV_16S, 0, 1, ksize=3, scale=.25))
        labels = [label for label in frame["labels"] if eligible(label) and not label.get("partial")]
        for mode in MODES:
            row = rows.get((name, mode))
            if row is None:
                continue
            boxes = [box for box in row["boxes"] if not box.get("partial") and box.get("quad")]
            quads = (np.asarray([box["quad"] for box in boxes], dtype=np.float32).reshape(-1, 4, 2)
                     * np.asarray(frame["size"], dtype=np.float32))
            iou, rms, max_error = match_geometry(labels, quads)
            yield Frame(name, mode, frame.get("category", "archive"), frame["split"],
                        proposal_features(boxes, quads, evidence), iou, rms, max_error,
                        np.array([not all(label.get("corner_visibility", [True] * 4)) for label in labels], dtype=bool),
                        np.array([label.get("border", "black") != "black" for label in labels], dtype=bool))
        del evidence, smooth, gray


def targets(frame):
    """Each physical black-border card contributes at most one positive proposal."""
    quality = frame.ious.copy()
    quality[frame.nonblack] = 0
    match = assigned(quality, .50)
    result = np.zeros(len(frame.features))
    for _, j, _ in match:
        result[j] = 1
    return result


def report(frames, scores, cutoff):
    """Use the existing corner matching rule and an independent IoU pass."""
    counts = dict(recalled=0, tight=0, hidden_tight=0, extras=0, worst_extras=0, nonblack=0)
    for frame, score in zip(frames, scores):
        keep = score >= cutoff
        black = ~frame.nonblack
        iou = frame.ious[black][:, keep]
        counts["recalled"] += len(assigned(iou, .50))
        rms = frame.corner_rms[black][:, keep]
        max_error = frame.corner_max[black][:, keep]
        matches = assigned(np.maximum(0, 1 - rms), .35)
        tight = [(i, j) for i, j, _ in matches if max_error[i, j] <= .10]
        counts["tight"] += len(tight)
        counts["hidden_tight"] += sum(frame.occluded[black][i] for i, _ in tight)
        extras = int(keep.sum()) - len(matches)
        counts["extras"] += extras
        counts["worst_extras"] = max(counts["worst_extras"], extras)
        if frame.nonblack.any():
            unmatched = np.flatnonzero(keep)[np.setdiff1d(np.arange(keep.sum()), [j for _, j, _ in matches])]
            counts["nonblack"] += len(assigned(frame.ious[frame.nonblack][:, unmatched], .50))
    return {k: int(v) for k, v in counts.items()}


def fit(frames, strength):
    features = np.concatenate([frame.features for frame in frames])
    labels = np.concatenate([targets(frame) for frame in frames])
    means = features.mean(axis=0)
    deviation = np.maximum(features.std(axis=0), 1e-6)
    design = np.column_stack((np.ones(len(labels)), (features - means) / deviation))
    coeff = np.zeros(design.shape[1])
    penalty = np.eye(len(coeff)) / strength
    penalty[0, 0] = 0
    for _ in range(24):
        probability = expit(design @ coeff)
        gradient = design.T @ (probability - labels) + penalty @ coeff
        curvature = probability * (1 - probability)
        hessian = design.T @ (design * curvature[:, None]) + penalty
        correction = np.linalg.solve(hessian, gradient)
        coeff -= correction
        if np.linalg.norm(correction) < 1e-6:
            break
    weights = coeff[1:] / deviation
    return weights, float(coeff[0] - weights @ means)


def rescore(model, frames, blend):
    weights, bias = model
    return [np.maximum(.04, (1 - blend) * f.features[:, 0] + blend * expit(bias + f.features @ weights))
            for f in frames]


def simple(frames):
    """Penalize strong overlap with a higher-scoring proposal."""
    return [f.features[:, 0] - .14 * f.features[:, FEATURES.index("best_stronger_iou")] for f in frames]


def best_with_budget(frames, scores, budget):
    tries = [(float(cut), report(frames, scores, cut)) for cut in CUTS]
    return max((row for row in tries if row[1]["extras"] <= budget),
               key=lambda row: (row[1]["tight"], row[1]["recalled"], -row[1]["extras"], row[0]))


def select_model(train):
    groups = np.random.default_rng(2048).permutation(sorted({f.name for f in train}))
    folds = []
    for fold in np.array_split(groups, 5):
        held_out = set(fold)
        folds.append(([i for i, f in enumerate(train) if f.name not in held_out],
                      [i for i, f in enumerate(train) if f.name in held_out]))
    trials = []
    for strength in (.1, 1., 10.):
        for blend in (.35, .65, 1.):
            estimates = [None] * len(train)
            for training, validation in folds:
                model = fit([train[i] for i in training], strength)
                for i, score in zip(validation, rescore(model, [train[i] for i in validation], blend)):
                    estimates[i] = score
            mask = [i for i, frame in enumerate(train) if frame.category == "all_black"]
            scores = [estimates[i] for i in mask]
            frames = [train[i] for i in mask]
            budget = len({f.name for f in frames}) * HALF_BUDGET * len(MODES)
            cut, metrics = best_with_budget(frames, scores, budget)
            trials.append((metrics["tight"], metrics["recalled"], -metrics["extras"], -strength,
                           strength, blend, cut, metrics))
    return max(trials)


def summarize(train, test, model, blend):
    results = {}
    for mode in MODES:
        dev, fresh = ([f for f in frames if f.mode == mode and f.category == "all_black"] for frames in (train, test))
        if not fresh:
            continue
        result = {}
        variants = (
            ("baseline", [f.features[:, 0] for f in dev], [f.features[:, 0] for f in fresh]),
            ("penalize_overlap", simple(dev), simple(fresh)),
            ("trained", rescore(model, dev, blend), rescore(model, fresh, blend)),
        )
        for name, dev_scores, test_scores in variants:
            cut, training = best_with_budget(dev, dev_scores, len(dev) * HALF_BUDGET)
            result[name] = {"dev_cutoff": cut, "dev": training, "fresh_at_dev_cutoff": report(fresh, test_scores, cut),
                            "fresh_at_025": report(fresh, test_scores, .25),
                            "fresh_at_060": report(fresh, test_scores, .60)}
            result[name]["fresh_area"] = {
                str(n): best_with_budget(fresh, test_scores, n) for n in (len(fresh) // 2, len(fresh), 2 * len(fresh))
            }
        results[mode] = result
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", required=True, type=Path)
    parser.add_argument("--development-replay", required=True, nargs="+", type=Path)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--evaluation-replay", required=True, nargs="+", type=Path)
    parser.add_argument("--archive-root", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    started = perf_counter()
    train = list(load_replays(fixture_split(args.development, "dev"), args.development_replay))
    if not train:
        parser.error("Development replay has no recognized mode and frame pairs")
    _, _, _, _, strength, blend, cut, cv = select_model(train)
    model = fit(train, strength)
    weights, bias = model
    print(f"Fit C={strength}, blend={blend}, cross-validation cutoff={cut} on {len(train)} development runs", flush=True)
    test = list(load_replays(fixture_split(args.evaluation, "test"), args.evaluation_replay))
    results = summarize(train, test, model, blend)
    archives = {}
    if args.archive_root:
        fixtures = [frame for frame in archive_boards(args.archive_root) if frame["labels"] and frame["file"].is_file()]
        frames = list(load_replays(fixtures, args.development_replay))
        for mode in MODES:
            group = [frame for frame in frames if frame.mode == mode]
            if not group:
                continue
            raw = [frame.features[:, 0] for frame in group]
            scored = rescore(model, group, blend)
            archives[mode] = {str(cutoff): {"baseline": report(group, raw, cutoff),
                                           "trained": report(group, scored, cutoff)}
                              for cutoff in (.04, .25, .45, .60)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"features": FEATURES, "blend": blend, "weights": weights.tolist(),
                                      "bias": float(bias), "C": strength, "cross_validation": cv,
                                      "development_runs": len(train), "evaluation_runs": len(test),
                                      "modes": results, "archives": archives},
                                     indent=2) + "\n", encoding="utf-8")
    print(f"Evaluated {len(test)} runs in {perf_counter() - started:.1f} seconds", flush=True)


if __name__ == "__main__":
    main()
