"""Train and evaluate a CPU verifier for OpenCV card proposals on synthetic boards."""

import argparse
import gzip
import json
import os
import time

import cv2
import numpy as np
from PIL import Image
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, confusion_matrix, roc_auc_score, roc_curve

from art_match import LOCAL, ROOT, descriptor
from augment_art import render_board
from detect_cards import detect_cards
from evaluate_boards import assigned, iou


SEED = 26071
IOU = .50
MIN_VISIBLE = .35
LEVELS = ("mild", "medium", "hard")
SLEEVES = ("none", "light", "dark")
CARD_WIDTHS = ((105, 166), (77, 123), (49, 85))
SLEEVE_SHADES = ((182, 240), (9, 46))
CELL_IDS = (np.arange(64)[:, None] // 8 * 6 + np.arange(48)[None, :] // 8) * 9


def split_prints():
    """Use known, unique artwork and keep existing recognition holdouts reserved."""
    old_split = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf-8"))
    old_labels = json.loads((ROOT / "data/test-labels.json").read_text(encoding="utf-8"))
    reserved_names = {row[1] for part in ("dev", "final") for row in old_split[part]}
    reserved_names.update(row["name"] for row in old_labels)
    reserved_ids = set(old_split["exclude_reference_ids"])
    files = {path.stem: path for path in (ROOT / "data/card-images").glob("*.jpg")}
    reserved_ids.update(path.stem for path in (ROOT / "data/test-images").glob("*.jpg"))

    metadata = {}
    for filename in ("unique-artwork.jsonl.gz", "scryfall-oracle-cards.jsonl.gz"):
        with gzip.open(ROOT / "data" / filename, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                id_, name = row["id"], row["name"]
                if id_ in files or id_ in reserved_ids or name in reserved_names:
                    face = next(iter(row.get("card_faces") or ()), {})
                    art = row.get("illustration_id") or face.get("illustration_id")
                    if art and row.get("legalities", {}).get("commander") == "legal":
                        metadata[id_] = (name, art)
    reserved_art = {art for id_, (name, art) in metadata.items() if id_ in reserved_ids or name in reserved_names}
    seeds = sorted(json.loads(LOCAL.read_text(encoding="utf-8")))
    reserved_paths = [path for path in (ROOT / "data/test-images").glob("*.jpg")]
    reserved_paths.extend(files[id_] for id_ in reserved_ids if id_ in files)
    fingerprints = [int(vector[:64], 16) for id_, name, vector in seeds if id_ in reserved_ids or name in reserved_names]
    for path in reserved_paths:
        with Image.open(path) as image:
            fingerprints.append(int.from_bytes(descriptor(image)[:32]))
    prints, used_art = [], set()
    for id_, name, vector in seeds:
        artwork = metadata.get(id_, (name, None))[1]
        fingerprint = int(vector[:64], 16)
        if (id_ not in files or id_ in reserved_ids or name in reserved_names
                or artwork in reserved_art or artwork in used_art
                or any((fingerprint ^ prior).bit_count() <= 30 for prior in fingerprints)):
            continue
        prints.append((id_, name, artwork, vector[:64], files[id_]))
        if artwork:
            used_art.add(artwork)
        fingerprints.append(fingerprint)
    if len(prints) < 30:
        raise RuntimeError(f"Need at least 30 non-reserved local artwork groups, found {len(prints)}")
    indices = np.random.default_rng(SEED).permutation(len(prints))
    train_end, dev_end = int(.65 * len(prints)), int(.82 * len(prints))
    split = dict(zip(("train", "dev", "test"), np.split(indices, [train_end, dev_end])))
    return {part: [prints[i] for i in selection] for part, selection in split.items()}


def visible_boxes(quads, size, *, with_indices=False):
    """Return full-card boxes with enough on-frame pixels remaining after overlap."""
    width, height = size
    occupied = np.zeros((height, width), dtype=bool)
    expected = []
    for index in range(len(quads) - 1, -1, -1):
        quad = quads[index]
        mask = cv2.fillConvexPoly(np.zeros((height, width), dtype=np.uint8), np.int32(quad), 1).astype(bool)
        full_area = cv2.contourArea(quad)
        if full_area and np.count_nonzero(mask & ~occupied) / full_area >= MIN_VISIBLE:
            ys, xs = np.where(mask)
            x, y = xs.min(), ys.min()
            box = (x / width, y / height, (xs.max() - x + 1) / width, (ys.max() - y + 1) / height)
            expected.append((index, box) if with_indices else box)
        occupied |= mask
    return expected


def features(proposal):
    card = cv2.resize(np.asarray(proposal["image"]), (48, 64), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(card, cv2.COLOR_RGB2GRAY)
    x, y, w, h = proposal["bbox"]
    geometry = [w, h, w * h, min(w / h, h / w), min(x, y, 1 - x - w, 1 - y - h)]
    perimeter = (gray[:5], gray[-5:], gray[:, :5], gray[:, -5:])
    strips = [measure for strip in perimeter for measure in [strip.mean(), strip.std(), (strip < 48).mean()]]
    center = gray[8:-8, 8:-8]
    intensity = [gray.mean(), gray.std(), center.mean(), center.std(), (gray > 235).mean()]
    dy, dx = np.gradient(gray.astype(np.float32))
    direction = ((np.arctan2(dy, dx) % np.pi) * (9 / np.pi)).astype(int).clip(0, 8)
    histogram = np.bincount((CELL_IDS + direction).ravel(), weights=np.hypot(dx, dy).ravel(), minlength=48*9)
    histogram = histogram.reshape(-1, 9)
    histogram /= np.maximum(1, np.linalg.norm(histogram, axis=1, keepdims=True))
    return np.r_[geometry, strips, intensity, histogram.ravel()]


def make_scenes(prints, count, seed):
    rng = np.random.default_rng(seed)
    scenes = []
    for i in range(count):
        level, sleeve = i % len(LEVELS), (i // len(LEVELS)) % len(SLEEVES)
        count_cards = int(rng.integers(3, 6))
        cards = []
        for j in rng.choice(len(prints), count_cards, replace=False):
            id_, name, _, _, path = prints[j]
            with Image.open(path) as image:
                cards.append((id_, name, image.convert("RGB")))
        width = int(rng.integers(*CARD_WIDTHS[level]))
        color = None
        if sleeve:
            color = tuple(int(value) for value in rng.integers(*SLEEVE_SHADES[sleeve - 1], 3))
        board, quads, _, _ = render_board(cards, seed + i, level, card_width=width, sleeve=color, clutter=True)
        frame = Image.fromarray(board)
        expected = visible_boxes(quads, frame.size)
        start = time.perf_counter()
        proposals = [item for item in detect_cards(frame) if item["detected"]]
        detected_time = time.perf_counter() - start
        start = time.perf_counter()
        rows = [features(item) for item in proposals]
        feature_time = time.perf_counter() - start
        boxes = [item["bbox"] for item in proposals]
        labels = [any(iou(target, box) > IOU for target in expected) for box in boxes]
        scenes.append({"expected": expected, "boxes": boxes, "features": rows, "labels": labels,
                       "level": LEVELS[level], "sleeve": SLEEVES[sleeve], "printed": count_cards,
                       "detector_ms": 1000 * detected_time, "feature_ms": 1000 * feature_time})
    return scenes


def proposal_rows(scenes):
    return np.vstack([row for scene in scenes for row in scene["features"]]), np.array(
        [label for scene in scenes for label in scene["labels"]], dtype=bool
    )


def attach_predictions(model, scenes, values):
    start = time.perf_counter()
    scores = model.predict_proba(values)[:, 1]
    elapsed = 1000 * (time.perf_counter() - start)
    offset = 0
    for scene in scenes:
        end = offset + len(scene["labels"])
        scene["scores"] = scores[offset:end]
        offset = end
    return elapsed / len(scenes)


def detection_metrics(scenes, threshold):
    labeled = proposals = true = exact_scenes = 0
    for scene in scenes:
        expected = scene["expected"]
        accepted = [box for box, score in zip(scene["boxes"], scene["scores"]) if score >= threshold]
        matches = len(assigned(expected, accepted, iou, IOU))
        labeled += len(expected)
        proposals += len(accepted)
        true += matches
        exact_scenes += matches == len(expected) == len(accepted)
    precision, recall = true / max(1, proposals), true / max(1, labeled)
    return {
        "scenes": len(scenes), "rendered_cards": sum(scene["printed"] for scene in scenes),
        "eligible_cards": labeled, "proposals_accepted": proposals, "true_positives": true,
        "false_positives": proposals - true, "false_negatives": labeled - true,
        "precision": precision, "recall": recall, "f1": 2 * precision * recall / max(1e-9, precision + recall),
        "scenes_exact": exact_scenes,
    }


def choose_threshold(dev):
    minimum_recall = detection_metrics(dev, 0)["recall"] * .95
    choices = [(float(t), detection_metrics(dev, t)) for t in np.arange(0, 1, .025)]
    return max(((t, m) for t, m in choices if m["recall"] >= minimum_recall),
               key=lambda pair: (pair[1]["precision"], pair[1]["recall"], -pair[0]))[0]


def plot_report(path, labels, scores, threshold):
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(1, 3, figsize=(11, 3.7), layout="constrained")
    baseline = np.ones_like(labels)
    for axis, name, decision in zip(axes[:2], ("OpenCV accepts all", "Trained verifier"),
                                    (baseline, scores >= threshold)):
        matrix = confusion_matrix(labels, decision, labels=[False, True])
        axis.imshow(matrix, cmap="Blues", vmin=0, vmax=max(labels.sum(), (~labels).sum()))
        axis.set(title=name, xlabel="Predicted proposal label", ylabel="Actual proposal label",
                 xticks=[0, 1], yticks=[0, 1], xticklabels=["reject", "keep"], yticklabels=["non-card", "card"])
        for i in range(2):
            for j in range(2):
                axis.text(j, i, f"{matrix[i, j]:,}", ha="center", va="center",
                          color="white" if matrix[i, j] > .60 * max(labels.sum(), (~labels).sum()) else "black")
    false_positive, true_positive, _ = roc_curve(labels, scores)
    axes[2].plot(false_positive, true_positive, label=f"Verifier AUROC {roc_auc_score(labels, scores):.3f}")
    axes[2].plot([0, 1], [0, 1], "--", color="gray", label="Accept-all baseline AUC 0.500")
    axes[2].set(title="Held-out proposal ROC", xlabel="False-positive rate", ylabel="True-positive rate",
                xlim=(0, 1), ylim=(0, 1.03))
    axes[2].legend(loc="lower right", fontsize=8)
    figure.suptitle("Synthetic board test set · OpenCV proposals · IoU > 0.50")
    figure.savefig(path)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="v1")
    parser.add_argument("--train-scenes", type=int, default=243)
    parser.add_argument("--dev-scenes", type=int, default=81)
    parser.add_argument("--test-scenes", type=int, default=90)
    args = parser.parse_args()
    if min(args.train_scenes, args.dev_scenes, args.test_scenes) < 9:
        parser.error("use at least nine scenes per split")
    if not args.version.replace("-", "").isalnum():
        parser.error("version must contain only letters, digits, or hyphens")
    output = ROOT / "results" / f"synthetic-board-detector-{args.version}"
    if output.with_suffix(".json").exists() or output.with_suffix(".svg").exists():
        parser.error("results already exist; set --version for a new experiment")

    cv2.setNumThreads(1)
    splits = split_prints()
    counts = {"train": args.train_scenes, "dev": args.dev_scenes, "test": args.test_scenes}
    report = {"seed": SEED, "iou_strictly_greater_than": IOU, "minimum_visible_fraction": MIN_VISIBLE,
              "model": "Random forest over border intensity, crop HOG, and proposal geometry",
              "proposal_labels": "Positive if the post-NMS OpenCV proposal overlaps an eligible card at IoU > 0.50.",
              "split_method": "Unique printing IDs, known Scryfall artwork IDs and 256-bit art-region "
                              "fingerprints (>30 differing bits). Existing recognition holdouts excluded.",
              "disjoint_split": {name: [{"id": id_, "name": label, "illustration_id": art, "artwork_fingerprint": hash_}
                                         for id_, label, art, hash_, _ in part] for name, part in splits.items()}}
    threshold = 0
    for offset, part in enumerate(("train", "dev", "test"), 1):
        scenes = make_scenes(splits[part], counts[part], SEED * offset)
        values, labels = proposal_rows(scenes)
        print(part, len(scenes), "scenes,", len(labels), "proposals,", int(labels.sum()), "positive", flush=True)
        if part == "train":
            model = RandomForestClassifier(n_estimators=140, min_samples_leaf=4, random_state=SEED, n_jobs=2)
            start = time.perf_counter()
            model.fit(values, labels)
            report["fit_ms"] = round(1000 * (time.perf_counter() - start), 1)
        predict_ms = attach_predictions(model, scenes, values)
        if part == "dev":
            threshold = choose_threshold(scenes)
        selected = 0 if part == "train" else threshold
        scores = np.concatenate([scene["scores"] for scene in scenes])
        metrics = {"baseline": detection_metrics(scenes, 0), "verifier": detection_metrics(scenes, selected),
                   "threshold": selected, "board_mean_detector_ms": float(np.mean([s["detector_ms"] for s in scenes])),
                   "board_mean_added_feature_ms": float(np.mean([s["feature_ms"] for s in scenes])),
                   "board_mean_added_prediction_ms": predict_ms}
        if part != "train":
            metrics["proposal_auc"] = roc_auc_score(labels, scores)
            metrics["proposal_average_precision"] = average_precision_score(labels, scores)
            metrics["baseline_proposal_average_precision"] = float(labels.mean())
            metrics["proposal_confusion_tn_fp_fn_tp"] = confusion_matrix(
                labels, scores >= selected, labels=[False, True]
            ).ravel().tolist()
            metrics["by_sleeve"] = {sleeve: {
                "baseline": detection_metrics([s for s in scenes if s["sleeve"] == sleeve], 0),
                "verifier": detection_metrics([s for s in scenes if s["sleeve"] == sleeve], selected),
            } for sleeve in SLEEVES}
            metrics["by_difficulty"] = {level: {
                "baseline": detection_metrics([s for s in scenes if s["level"] == level], 0),
                "verifier": detection_metrics([s for s in scenes if s["level"] == level], selected),
            } for level in LEVELS}
        report[part] = metrics
        if part == "test":
            plot_report(output.with_suffix(".svg"), labels, scores, selected)
            print(json.dumps({key: metrics[key] for key in ("threshold", "proposal_auc", "baseline", "verifier")}))
    output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
