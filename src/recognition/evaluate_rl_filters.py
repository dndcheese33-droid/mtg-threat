"""Frozen offline comparison of filtered references and query normalization."""

import argparse
from functools import lru_cache
import json
from multiprocessing import get_context
from multiprocessing.context import TimeoutError
from statistics import median
from time import perf_counter

import cv2
import numpy as np
from PIL import Image

from art_match import INDEX, POPCOUNT, ROOT, descriptor
from detect_cards import detect_cards
from evaluate_boards import WIDTHS, assigned, iou, synthetic
from evaluate_catalog_sizes import holdout
from rl_photometry import OUTPUT, RL_FILTERS_ENABLED, WORK, normalize, simulate


ARMS = ("baseline", "A", "B", "C")
RESULT = OUTPUT / "evaluation-v1.json"


@lru_cache(maxsize=1)
def models():
    summary = json.loads((OUTPUT / "fit_summary.json").read_text(encoding="utf-8"))
    return {key: json.loads((OUTPUT / f"{key}.json").read_text(encoding="utf-8"))
            for key, row in summary.items() if row["status"] == "fitted"}


def signature(params):
    # Fixed tolerances, expressed in the units of the fitted parameters.
    return np.concatenate([
        [params["blur_sigma"] / .35, params["veil"] / .04, params["noise_sigma"] / .015,
         params["jpeg_quality_proxy"] / 15],
        np.asarray(params["tone"])[:, [3, 8, 12]].ravel() / .07,
        np.asarray(params["matrix"]).ravel() / .15,
        np.asarray(params["illumination"]).ravel() / .06,
    ])


def representatives(excluded=None):
    values = {key: signature(params) for key, params in models().items() if key != excluded}
    distance = lambda a, b: float(np.sqrt(np.mean((values[a] - values[b]) ** 2)))
    clusters = []
    for key in values:
        for cluster in clusters:
            if max(distance(key, other) for other in cluster) <= .65:
                cluster.append(key)
                break
        else:
            clusters.append([key])
    medoids = [min(cluster, key=lambda key: sum(distance(key, other) for other in cluster))
               for cluster in clusters[:10]]
    return clusters, medoids


@lru_cache(maxsize=1)
def gallery():
    with INDEX.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    ids, labels, vectors = zip(*rows)
    matrix = np.frombuffer(b"".join(map(bytes.fromhex, vectors)), np.uint8).reshape(-1, 52)
    return ids, np.asarray(labels, dtype=object), matrix


def describe(image):
    return descriptor(Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))


def variant_paths():
    paths = {path.stem: path for path in (ROOT / "data/card-images").glob("*.jpg")}
    paths.update({path.stem: path for path in (WORK / "normals").glob("*.jpg")})
    return paths


def make_variant(task):
    printing, path, key = task
    image = cv2.imread(str(path))
    if image is None:
        return None
    return (printing, key, describe(simulate(image, models()[key], 140)).hex())


@lru_cache(maxsize=10)
def variants(keys):
    cache = json.loads((WORK / "descriptors.json").read_text(encoding="utf-8"))
    by_id = dict(zip(*gallery()[:2]))
    rows = [(printing, by_id[printing], vector) for printing, key, vector in cache if key in keys]
    ids, labels, vectors = zip(*rows)
    return ids, np.asarray(labels, dtype=object), np.frombuffer(b"".join(map(bytes.fromhex, vectors)), np.uint8).reshape(-1, 52)


def scores(matrix, query):
    differences = POPCOUNT[matrix[:, :40] ^ query[:40]]
    histograms = np.abs(matrix[:, 40:].astype(np.int16) - query[40:]).sum(axis=1)
    return 1 - .62 * differences[:, :32].sum(axis=1) / 256 - .23 * differences[:, 32:].sum(axis=1) / 64 - .15 * histograms / 1530


@lru_cache(maxsize=6)
def eligible(keys, excluded, augmented=False):
    ids, names, matrix = variants(keys) if augmented else gallery()
    if not excluded:
        return names, matrix
    keep = np.array([printing not in excluded for printing in ids])
    return names[keep], matrix[keep]


def rank(image, truth, keys, excluded, arm):
    start = perf_counter()
    queries = [np.frombuffer(describe(image), np.uint8)]
    if arm in ("B", "C"):
        queries = [np.frombuffer(describe(normalize(image, models()[key])), np.uint8) for key in keys]
    labels, matrix = eligible(keys, excluded)
    values = np.maximum.reduce([scores(matrix, query) for query in queries])
    if arm in ("A", "C"):
        added_labels, added_matrix = eligible(keys, excluded, True)
        values = np.concatenate((values, np.maximum.reduce([scores(added_matrix, query) for query in queries])))
        labels = np.concatenate((labels, added_labels))
    correct = values[labels == truth]
    if len(correct):
        peak = correct.max()
        # Count distinct stronger names, with stable ordering for exact ties.
        first = np.flatnonzero((labels == truth) & (values == peak))[0]
        ahead = (values > peak) | ((values == peak) & (np.arange(len(values)) < first))
        position = 1 + len(set(labels[ahead]) - {truth})
    else:
        position = None
    return {"rank": position, "ms": round((perf_counter() - start) * 1000, 2)}


def measure(image, name, keys, excluded):
    return {"name": name, **{arm: rank(image, name, keys, excluded, arm) for arm in ARMS}}


def evaluate(task):
    kind, item, width = task
    cv2.setNumThreads(1)
    keys = tuple(representatives(item if kind == "leave-one-out" else None)[1])
    if kind == "leave-one-out":
        with np.load(WORK / f"{item}.npz") as data:
            image = data["photo"]
        return [measure(image, models()[item]["name"], keys, frozenset())]
    cases, excluded, boards, board_excluded = fixtures()
    if kind.startswith("holdout"):
        case = cases[item]
        image = cv2.imread(str(case["image"]))
        height, original_width = image.shape[:2]
        image = cv2.resize(image, (width, round(height * width / original_width)), interpolation=cv2.INTER_AREA)
        if kind.endswith("simulated"):
            image = simulate(image, models()[keys[item % len(keys)]], width, np.random.default_rng(921 + item))
        return [measure(image, case["name"], keys, excluded)]
    prints = boards[item]

    def appearance(rgb, index):
        filt = keys[(item + index) % len(keys)]
        return simulate(rgb[..., ::-1], models()[filt], width, np.random.default_rng(731 + item * 10 + index))[..., ::-1]

    board, expected = synthetic(prints, width, 1755 + 2 * item, wide=True,
                                photometric=appearance if kind.endswith("simulated") else None)
    detected = [hit for hit in detect_cards(board) if hit["detected"]]
    pairing = assigned(list(enumerate(expected)), detected, lambda a, b: iou(a[1][0], b["bbox"]), .40)
    by_position = {index: hit for (index, _), hit in pairing}
    rows = []
    for index, (_, name) in enumerate(expected):
        if index in by_position:
            image = np.asarray(by_position[index]["image"])[..., ::-1]
            rows.append(measure(image, name, keys, board_excluded))
        else:
            rows.append({"name": name, **{arm: {"rank": None, "ms": None} for arm in ARMS}})
    return rows


@lru_cache(maxsize=1)
def fixtures():
    cases, _ = holdout()
    excluded = frozenset(case["image"].stem for case in cases)
    split = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf-8"))
    boards = [split["final"][i:i + 2] for i in range(0, 12, 2)]
    return cases, excluded, boards, frozenset(split["exclude_reference_ids"])


def summary(rows):
    return {arm: {"top1": sum(row[arm]["rank"] == 1 for row in rows),
                  "top5": sum(0 < (row[arm]["rank"] or 0) <= 5 for row in rows),
                  "n": len(rows), "median_rank_ms": median([row[arm]["ms"] for row in rows
                                                           if row[arm]["ms"] is not None] or [0])}
            for arm in ARMS}


def run_pool(tasks, operation, skips):
    context = get_context("spawn")
    pool = context.Pool(1)
    try:
        for task in tasks:
            try:
                yield task, pool.apply_async(operation, (task,)).get(timeout=60)
            except TimeoutError:
                skips.append({"item": tuple(map(str, task)), "status": "timeout after 60 seconds"})
                pool.terminate()
                pool.join()
                pool = context.Pool(1)
    finally:
        pool.terminate()
        pool.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-rl-filters", action="store_true", default=RL_FILTERS_ENABLED)
    args = parser.parse_args()
    if not args.enable_rl_filters:
        return
    if RESULT.exists():
        parser.error("This frozen evaluation version has already been run.")
    paths = variant_paths()
    ids = set(gallery()[0])
    tasks = [(printing, paths[printing], key) for printing in sorted(paths.keys() & ids) for key in models()]
    skips = []
    cache = [row for _, row in run_pool(tasks, make_variant, skips) if row is not None]
    (WORK / "descriptors.json").write_text(json.dumps(cache), encoding="utf-8")
    clusters, keys = representatives()
    cluster_rows = [row for row in cache if row[1] in keys]
    # Measure a concrete descriptor-only browser shard without modifying web/.
    shard = WORK / "rl-filter-shard.js"
    shard.write_text("window.MTG_RL_FILTER_DESCRIPTORS=" + json.dumps(cluster_rows, separators=(",", ":")) + ";\n",
                     encoding="utf-8")
    cases, _, boards, _ = fixtures()
    tasks = [("leave-one-out", key, None) for key in models()]
    for width in WIDTHS:
        for kind, count in (("holdout-clean", len(cases)), ("holdout-simulated", len(cases)),
                            ("boards-clean", len(boards)), ("boards-simulated", len(boards))):
            tasks.extend((kind, index, width) for index in range(count))
    groups = {}
    for (kind, item, width), rows in run_pool(tasks, evaluate, skips):
        group = kind if width is None else f"{kind}-{width}"
        groups.setdefault(group, []).extend({"item": item, **row} for row in rows)
    report = {"clusters": clusters, "representatives": keys, "indexed_printings": len(ids),
              "variant_printings": len(set(row[0] for row in cluster_rows)), "variants": len(cluster_rows),
              "variant_raw_descriptor_bytes": 52 * len(cluster_rows), "projected_full_shard_bytes":
              round(shard.stat().st_size * len(ids) / len(set(row[0] for row in cluster_rows))),
              "browser_trial_shard_bytes": shard.stat().st_size, "skipped": skips,
              "metrics": {group: summary(rows) for group, rows in groups.items()}, "rows": groups}
    with RESULT.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
