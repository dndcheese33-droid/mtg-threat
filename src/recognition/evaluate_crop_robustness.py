"""Compare paired training views with and without deliberately misaligned crops."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from PIL import Image
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, roc_auc_score, roc_curve
from threadpoolctl import threadpool_limits

from art_match import ROOT, descriptor
from augment_art import render_board
from evaluate_supervised_art import (
    SEED, SHORTLIST, baseline, evaluate_samples, indexed_reference, pair_results, partition, rank_cases, shortlist,
)


OUTPUT = ROOT / "results/supervised-crop-robustness.json"
BAD_CROPS = ("inside_trim", "outside_padding", "mixed_skew")
UNIT_SQUARE = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])


def misaligned_quad(quad, kind, rng):
    """Project normalized crop errors onto planted board geometry."""
    amount = rng.uniform(.055, .18, (4, 2))
    inward = np.float32([[1, 1], [-1, 1], [-1, -1], [1, -1]])
    if kind == "outside_padding":
        inward *= -1
    elif kind == "mixed_skew":
        # One corner stays nearly aligned. Both the sign and amount vary per edge.
        signs = rng.choice((-1, 1), 8)
        signs[rng.choice(8, 2, replace=False)] = [-1, 1]
        inward *= signs.reshape(4, 2)
        amount[rng.integers(4)] *= .2
    positions = np.float32(UNIT_SQUARE + inward * amount)
    transform = cv2.getPerspectiveTransform(UNIT_SQUARE, quad)
    return cv2.perspectiveTransform(positions[None, :, :], transform)[0]


def describe_crop(board, quad, square):
    transform = cv2.getPerspectiveTransform(quad, square)
    return descriptor(Image.fromarray(cv2.warpPerspective(board, transform, (160, 224))))


def view_groups(rows, images, seed):
    """Yield paired crop descriptors over the same source boards and planted cards."""
    for start in range(0, len(rows), 3):
        group = rows[start:start + 3]
        cards = []
        for row in group:
            with Image.open(images[row.id]) as image:
                cards.append((row.id, row.name, image.convert("RGB")))
        for row, (_, _, image) in zip(group, cards):
            yield row, -1, -1, descriptor(image), {}
        for repeat in range(3):
            for level in range(3):
                board_seed = seed + start * 100 + repeat * 10 + level
                board, quads, square, rng = render_board(cards, board_seed, level)
                error_rng = np.random.default_rng(board_seed + 123_456)
                for row, quad in zip(group, quads):
                    standard = (quad + rng.uniform(-1.4 - level, 1.4 + level, (4, 2))).astype(np.float32)
                    bad = {kind: describe_crop(board, misaligned_quad(quad, kind, error_rng), square)
                           for kind in BAD_CROPS}
                    yield row, repeat, level, describe_crop(board, standard, square), bad


def training_pairs(samples, reference):
    features, labels = [], []
    for row, vector in samples:
        names, matrix = shortlist(vector, *reference, row.name, training=True)
        if len(names) > SHORTLIST:
            # Reuse the forced positive while keeping pair counts equal between arms.
            del names[-2]
            matrix = np.delete(matrix, -2, axis=0)
        features.append(matrix)
        labels.append(np.array([name == row.name for name in names]))
    return np.concatenate(features), np.concatenate(labels)


def evaluation_views(rows, images, seed):
    for row, repeat, _, normal, bad in view_groups(rows, images, seed):
        yield row, "clean" if repeat < 0 else "standard_crop", normal
        for kind, vector in bad.items():
            yield row, kind, vector


def summarize(rankings, threshold=None):
    results = {}
    for condition in ("overall", "clean", "standard_crop", "bad_crop", *BAD_CROPS):
        group = [row for row in rankings if condition == "overall" or row[1] == condition
                 or (condition == "bad_crop" and row[1] in BAD_CROPS)]
        top1 = sum(truth == ranking[0] for truth, _, _, _, ranking, _ in group)
        top5 = sum(truth in ranking[:5] for truth, _, _, _, ranking, _ in group)
        times = [ms for *_, ms in group]
        detail = {"queries": len(group), "top1": top1, "top5": top5,
                  "top1_pct": round(100 * top1 / len(group), 2), "top5_pct": round(100 * top5 / len(group), 2),
                  "shortlist_hits": sum(truth in names for truth, _, names, _, _, _ in group),
                  "ranking_ms_median": round(float(np.median(times)), 3),
                  "ranking_ms_p95": round(float(np.percentile(times, 95)), 3)}
        if threshold is not None:
            labels, scores = pair_results(group)
            detail["pair_roc_auc"] = round(roc_auc_score(labels, scores), 5) if len(np.unique(labels)) > 1 else None
            detail["pair_confusion"] = confusion_matrix(labels, scores >= threshold, labels=[0, 1]).tolist()
        results[condition] = detail
    return results


def candidate_roc(labels, scores):
    false_positive, true_positive, score_thresholds = roc_curve(labels, scores)
    return {
        "auc": round(roc_auc_score(labels, scores), 5),
        "false_positive_rate": false_positive.tolist(),
        "true_positive_rate": true_positive.tolist(),
        "score_threshold": [None, *score_thresholds[1:].tolist()],
    }


def plot_bad_crop_roc(roc, output_path):
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
    from matplotlib import rc_context
    from matplotlib.figure import Figure

    series = (
        ("existing_score", "Existing weighted score", "#425a74"),
        ("standard_views", "Standard training", "#ba5b36"),
        ("bad_quad_views", "Bad-quad training", "#287767"),
    )
    with rc_context({"svg.fonttype": "none", "svg.hashsalt": "supervised-crop-robustness"}):
        figure = Figure(figsize=(6.6, 4.6), layout="constrained")
        axes = figure.subplots()
        axes.plot([0, 1], [0, 1], color="#818a95", linestyle="--", linewidth=1, label="Chance")
        for name, label, color in series:
            curve = roc["curves"][name]
            axes.plot(curve["false_positive_rate"], curve["true_positive_rate"], color=color,
                      linewidth=2.1, label=f"{label} ({curve['auc']:.3f} AUC)")
        axes.set(xlabel="False positive rate", ylabel="True positive rate", xlim=(0, 1), ylim=(0, 1.015),
                 title=f"Bad-crop candidate ROC\n{roc['queries']:,} held-out crops · 30-name shortlist")
        axes.grid(alpha=.18, linewidth=.7)
        axes.legend(loc="lower right", framealpha=.95)
        figure.savefig(output_path, format="svg", metadata={"Date": None,
                       "Title": "Bad-crop candidate ROC",
                       "Description": "Held-out final shortlists comparing an existing score and two trained rerankers."})


def run(output_path):
    if output_path.exists():
        raise FileExistsError(f"Frozen result already exists: {output_path}")
    roc_path = output_path.with_name(f"{output_path.stem}-roc.svg")
    if roc_path.exists():
        raise FileExistsError(f"ROC figure already exists: {roc_path}")
    cv2.setNumThreads(1)
    started = perf_counter()
    queries, references, images, _, cached_views = partition()
    local_train = [row for row in references["train"][0] if row.id in images]
    np.random.default_rng(SEED + 1).shuffle(local_train)
    print(f"Training with {len(queries['train'])} cached and {len(local_train)} local prints.", flush=True)
    common = training_pairs(((row, vector) for row in queries["train"] for vector in cached_views[row.id].values()),
                            references["train"])
    normal, treatment = [], []
    for row, repeat, level, ordinary, bad in view_groups(local_train, images, SEED + 5_000):
        normal.append((row, ordinary))
        choice = BAD_CROPS[(repeat + level) % len(BAD_CROPS)]
        treatment.append((row, bad[choice] if repeat >= 1 else ordinary))

    models, train_info = {}, {}
    for name, samples in (("standard_views", normal), ("bad_quad_views", treatment)):
        extra_x, extra_y = training_pairs(samples, references["train"])
        x = np.vstack((common[0], extra_x))
        y = np.concatenate((common[1], extra_y))
        model = HistGradientBoostingClassifier(
            max_iter=100, max_leaf_nodes=15, min_samples_leaf=25, l2_regularization=2,
            class_weight="balanced", early_stopping=False, random_state=SEED,
        )
        start = perf_counter()
        model.fit(x, y)
        train_info[name] = {"pairs": len(y), "positive_pairs": int(y.sum()),
                            "fit_seconds": round(perf_counter() - start, 3)}
        models[name] = model

    print("Calibrating candidate thresholds on development prints.", flush=True)
    thresholds, evaluation, gallery_info = {}, {}, {}
    for split, seed in (("dev", SEED + 10_000), ("final", SEED + 20_000)):
        records, vectors, indexed = indexed_reference(references[split], queries[split])
        gallery_info[split] = {"prints": len(records), "names": len({row.name for row in records}),
                               "indexed_query_prints": indexed, "query_prints": [vars(row) for row in queries[split]]}
        cases = evaluate_samples(evaluation_views(queries[split], images, seed), (records, vectors))
        metrics = {"existing_score": summarize(list(rank_cases(cases)))}
        if split == "final":
            bad_cases = [case for case in cases if case[1] in BAD_CROPS]
            bad_labels = np.concatenate([[name == row.name for name in names] for row, _, names, _, _ in bad_cases])
            baseline_scores = np.concatenate([baseline(features) for _, _, _, features, _ in bad_cases])
            bad_roc = {
                "split": "final", "queries": len(bad_cases), "candidate_pairs": len(bad_labels),
                "positive_pairs": int(bad_labels.sum()),
                "points": "ROC vertices after redundant collinear points are omitted. A null threshold represents positive infinity.",
                "curves": {"existing_score": candidate_roc(bad_labels, baseline_scores)},
            }
        for name, model in models.items():
            rankings = list(rank_cases(cases, model))
            if split == "dev":
                labels, scores = pair_results(rankings)
                thresholds[name] = float(max(np.linspace(.05, .95, 91),
                                             key=lambda value: balanced_accuracy_score(labels, scores >= value)))
            metrics[name] = summarize(rankings, thresholds[name])
            if split == "final":
                labels, scores = pair_results([row for row in rankings if row[1] in BAD_CROPS])
                assert np.array_equal(labels, bad_labels)
                bad_roc["curves"][name] = candidate_roc(labels, scores)
        evaluation[split] = metrics
        if split == "dev":
            print("Models and thresholds frozen. Evaluating final prints.", flush=True)

    report = {
        "seed": SEED,
        "protocol": {
            "split": "Existing artwork- and identity-disjoint trained, development and final partitions; historical holdouts excluded from fitting.",
            "reference": "Exact clean copies from the fixed art index are available only as gallery references for development and final queries.",
            "training": "Both arms share all accepted cached views. Both also get ten matched local views per eligible train print. Treatment replaces six ordinary crops per print with misaligned crops, pairing on the underlying rendered board. Model settings and training-pair counts are held fixed; a forced positive replaces the lowest ranked negative if retrieval misses the label.",
            "evaluation": "For each frozen print: one raw clean crop, nine standard crops and 27 misaligned crops. Both models and the existing scorer see identical query descriptors and the same top-30-name shortlist.",
            "distortions": "Inside trim, outside background, and mixed skew are computed from planted quads independently of the detector. Most corner coordinate offsets are 5.5–18% of card extent. Mixed skew keeps one corner closer to alignment.",
            "latency": "Single-thread CPU gallery retrieval and reranking per query; excludes JPEG read, rendering, descriptor extraction, OCR and detection.",
            "pair_confusion": "Rows actual negative/positive, columns predicted negative/positive. Threshold per model maximizes development pair balanced accuracy and is fixed for final.",
        },
        "train": {"downloaded_prints": 0, "cached_prints": len(queries["train"]), "common_pairs": len(common[1]),
                  "local_prints": len(local_train), "local_names": len({row.name for row in local_train}),
                  "local_views_per_arm": len(normal), "gallery_prints": len(references["train"][0]),
                  "gallery_names": len({row.name for row in references["train"][0]}), "models": train_info},
        "galleries": gallery_info, "dev_pair_thresholds": thresholds, **evaluation,
        "bad_crop_candidate_roc": bad_roc,
        "wall_seconds": round(perf_counter() - started, 3),
    }
    plot_bad_crop_roc(bad_roc, roc_path)
    with output_path.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write("\n")
    for name, metrics in evaluation["final"].items():
        print(name, {kind: (metrics[kind]["top1"], metrics[kind]["top5"], metrics[kind]["queries"])
                     for kind in ("clean", "standard_crop", "bad_crop")}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    path = args.output.resolve()
    if not path.is_relative_to(ROOT):
        parser.error("The report path must be in the repository.")
    with threadpool_limits(limits=1):
        run(path)
