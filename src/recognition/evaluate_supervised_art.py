"""Offline artwork-disjoint evaluation of supervised descriptor reranking."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
import gzip
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
from time import perf_counter

import cv2
import numpy as np
from PIL import Image
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, roc_auc_score, roc_curve
from threadpoolctl import threadpool_limits

from art_match import AUGMENTED, POPCOUNT, ROOT, _load, descriptor
from augment_art import TAGS, boards


SEED = 4433
SHORTLIST = 30
TRAIN_NAMES = 240
SPLITS = ("train", "dev", "final")
OUTPUT = ROOT / "results/supervised-art-rerank-v1.json"
INDEXED_OUTPUT = ROOT / "results/supervised-art-rerank-indexed-diagnostic.json"


@dataclass(frozen=True)
class Print:
    id: str
    name: str
    art: str


def identity_split(name, frozen_names):
    if name in frozen_names:
        return frozen_names[name]
    bucket = int.from_bytes(hashlib.blake2s(f"{SEED}:{name}".encode(), digest_size=4).digest()) % 10
    return "train" if bucket < 4 else "dev" if bucket < 6 else "final"


def load_prints(ids):
    metadata = {}
    names_by_art = defaultdict(set)
    for filename in ("unique-artwork.jsonl.gz", "scryfall-oracle-cards.jsonl.gz"):
        with gzip.open(ROOT / "data" / filename, "rt", encoding="utf-8") as source:
            for line in source:
                row = json.loads(line)
                if row["id"] not in ids or row.get("legalities", {}).get("commander") != "legal":
                    continue
                face = (row.get("card_faces") or [{}])[0]
                art = row.get("illustration_id") or face.get("illustration_id")
                if art:
                    metadata[row["id"]] = Print(row["id"], row["name"], art)
                    names_by_art[art].add(row["name"])
    # An illustration assigned to multiple names could cross identity partitions.
    return {id_: row for id_, row in metadata.items() if len(names_by_art[row.art]) == 1}


def training_views(allowed):
    """Keep only complete cached boards with all neighboring prints in train."""
    views = {}

    def consume(batch):
        cards = [(id_, name) for id_, name, condition, _ in batch if condition == "clean"]
        expected = [(id_, name, condition) for condition in TAGS for id_, name in cards]
        if not 1 <= len(cards) <= 3 or expected != [row[:3] for row in batch]:
            return
        if any(id_ not in allowed or name != allowed[id_].name for id_, name in cards):
            return
        for id_, _, condition, vector in batch:
            views.setdefault(id_, {})[condition] = bytes.fromhex(vector)

    batch = []
    with AUGMENTED.open(encoding="utf-8") as source:
        for line in source:
            if not line.endswith("\n"):
                continue
            key, name, vector = json.loads(line)
            id_, condition = key.rsplit(":", 1)
            if condition == "clean" and batch and batch[-1][2] != "clean":
                consume(batch)
                batch.clear()
            batch.append((id_, name, condition, vector))
    consume(batch)
    return views


def partition():
    ids, names, data = _load("offline-rerank-v1", False)
    index = {id_: i for i, id_ in enumerate(ids)}
    images = {path.stem: path for path in (ROOT / "data/card-images").glob("*.jpg")}
    frozen = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf-8"))
    frozen_names = {name: split for split in ("dev", "final") for _, name in frozen[split]}
    reserved = {id_ for split in ("dev", "final") for id_, _ in frozen[split]}
    historical = json.loads((ROOT / "data/test-labels.json").read_text(encoding="utf-8"))
    reserved.update(PureWindowsPath(row["image"]).stem for row in historical)
    # Reconstruct the first three local hash entries per name used by the 111-print holdout.
    historical_groups = defaultdict(list)
    for row in json.loads((ROOT / "src/recognition/card_hashes.json").read_text(encoding="utf-8")):
        if row["scryfall_id"] in images:
            historical_groups[row["name"]].append(row["scryfall_id"])
    reserved.update(id_ for group in historical_groups.values() for id_ in sorted(group)[:3])
    known = load_prints(set(index) | images.keys() | reserved)
    reserved_art = {known[id_].art for id_ in reserved if id_ in known}
    galleries = {split: defaultdict(list) for split in SPLITS}
    for id_, name in zip(ids, names):
        row = known.get(id_)
        if not row or row.name != name or id_ in reserved:
            continue
        split = identity_split(name, frozen_names)
        if split != "train" or row.art not in reserved_art:
            galleries[split][name].append(row)

    allowed = {row.id: row for group in galleries["train"].values() for row in group}
    views = training_views(allowed)
    rng = np.random.default_rng(SEED)
    queries = {split: [] for split in SPLITS}
    train_names = sorted(galleries["train"])
    rng.shuffle(train_names)
    for name in train_names:
        group = galleries["train"][name]
        arts = {row.art for row in group}
        available = [row for row in group if row.id in views]
        if len(arts) < 3 or not available:
            continue
        by_art = {row.art: row for row in sorted(available, key=lambda row: row.id)}
        examples = list(by_art.values())
        rng.shuffle(examples)
        queries["train"].extend(examples[:min(2, len(arts) - 1)])
        if len({row.name for row in queries["train"]}) >= TRAIN_NAMES:
            break

    for split in ("dev", "final"):
        for frozen_id, name in frozen[split]:
            candidates = [row for row in known.values() if row.name == name and row.id in images
                          and (row.id == frozen_id or row.id not in reserved)]
            remaining = {row.art for row in galleries[split][name]}
            selected = set()
            for row in sorted(candidates, key=lambda row: (row.id != frozen_id, row.id)):
                if row.art in selected or not remaining - {row.art}:
                    continue
                queries[split].append(row)
                selected.add(row.art)
                remaining.discard(row.art)
                if len(selected) == 3:
                    break

    references = {}
    for split in SPLITS:
        query_art = {row.art for row in queries[split]}
        records = [row for group in galleries[split].values() for row in group if row.art not in query_art]
        references[split] = (records, data[[index[row.id] for row in records]])
        assert {row.name for row in queries[split]} <= {row.name for row in records}
        assert not query_art.intersection(row.art for row in records)
    for field in ("id", "art", "name"):
        sets = [{getattr(row, field) for row in queries[split] + references[split][0]} for split in SPLITS]
        assert len(set.union(*sets)) == sum(map(len, sets)), f"Cross-partition overlap for {field}"
    train = queries["train"] + references["train"][0]
    assert not reserved.intersection(row.id for row in train)
    assert not reserved_art.intersection(row.art for row in train)
    return queries, references, images, reserved, views


def distance_features(query, references):
    bits = POPCOUNT[references[:, :40] ^ query[:40]].reshape(-1, 5, 8).sum(axis=2) / 64
    hist = np.abs(references[:, 40:].astype(np.int16) - query[40:]).reshape(-1, 3, 4).sum(axis=2) / 510
    return np.column_stack((bits, hist))


def baseline(features):
    return 1 - .62 * features[:, :4].mean(axis=1) - .23 * features[:, 4] - .15 * features[:, 5:].mean(axis=1)


def shortlist(vector, records, gallery, truth, training=False):
    query = np.frombuffer(vector, dtype=np.uint8)
    features = distance_features(query, gallery)
    scores = baseline(features)
    indices = []
    seen = set()
    for i in np.argsort(-scores, kind="stable"):
        name = records[i].name
        if name not in seen:
            indices.append(i)
            seen.add(name)
        if len(indices) == SHORTLIST:
            break
    if training and truth not in seen:
        positives = [i for i, row in enumerate(records) if row.name == truth]
        indices.append(max(positives, key=scores.__getitem__))
    return [records[i].name for i in indices], features[indices]


def rendered_samples(queries, images, seed):
    for start in range(0, len(queries), 3):
        group = queries[start:start + 3]
        cards = []
        for row in group:
            with Image.open(images[row.id]) as image:
                cards.append((row.id, row.name, image.convert("RGB")))
        for row, (_, _, image) in zip(group, cards):
            yield row, "clean", descriptor(image)
        for repeat in range(3):
            for level, condition in enumerate(TAGS[1:]):
                for row, crop in zip(group, boards(cards, seed + start * 100 + repeat * 10 + level, level)):
                    yield row, condition, descriptor(crop)


def evaluate_samples(samples, reference):
    cases = []
    for row, condition, vector in samples:
        start = perf_counter()
        names, features = shortlist(vector, *reference, row.name)
        cases.append((row, condition, names, features, (perf_counter() - start) * 1000))
    return cases


def rank_cases(cases, model=None):
    for row, condition, names, features, baseline_ms in cases:
        start = perf_counter()
        probabilities = model.predict_proba(features)[:, 1] if model is not None else None
        order = np.argsort(-probabilities, kind="stable") if probabilities is not None else range(len(names))
        ranking = [names[i] for i in order]
        elapsed = baseline_ms + (perf_counter() - start) * 1000
        yield row.name, condition, names, probabilities, ranking, elapsed


def summarize(rankings, threshold=None):
    rows = list(rankings)
    scores = {}
    for condition in ("overall", *TAGS):
        group = [row for row in rows if condition == "overall" or row[1] == condition]
        scores[condition] = {
            "queries": len(group),
            "top1": sum(truth == ranking[0] for truth, _, _, _, ranking, _ in group),
            "top5": sum(truth in ranking[:5] for truth, _, _, _, ranking, _ in group),
            "shortlist_hits": sum(truth in names for truth, _, names, _, _, _ in group),
            "ranking_ms_median": round(float(np.median([ms for *_, ms in group])), 3),
            "ranking_ms_p95": round(float(np.percentile([ms for *_, ms in group], 95)), 3),
        }
    if threshold is not None:
        labels, probabilities = pair_results(rows)
        scores["pairs"] = {"roc_auc": round(roc_auc_score(labels, probabilities), 5),
                           "confusion": confusion_matrix(labels, probabilities >= threshold, labels=[0, 1]).tolist()}
    return scores


def pair_results(rows):
    labels = np.concatenate([[name == truth for name in names] for truth, _, names, *_ in rows])
    probabilities = np.concatenate([predictions for _, _, _, predictions, *_ in rows])
    return labels, probabilities


def indexed_reference(reference, queries):
    ids, _, gallery = _load("offline-rerank-v1", False)
    by_id = {id_: i for i, id_ in enumerate(ids)}
    records, descriptors = reference
    # The clean indexed copy is used as a reference only, as in an exact-print scan.
    repeats = [row for row in queries if row.id in by_id]
    return records + repeats, np.vstack((descriptors, gallery[[by_id[row.id] for row in repeats]])), len(repeats)


def plot_pairs(cases, rankings, model_name, output_path):
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
    from matplotlib.figure import Figure

    labels, scores = pair_results(rankings)
    baseline_scores = np.concatenate([baseline(features) for _, _, _, features, _ in cases])
    figure = Figure(figsize=(7, 5), layout="constrained")
    axes = figure.subplots()
    axes.plot([0, 1], [0, 1], color="#808080", linestyle="--", label="Chance")
    for name, values in (("Existing score", baseline_scores), (model_name.replace("_", " ").capitalize(), scores)):
        false_positive, true_positive, _ = roc_curve(labels, values)
        axes.plot(false_positive, true_positive, label=f"{name} ({roc_auc_score(labels, values):.3f} AUC)")
    axes.set(xlabel="False positive rate", ylabel="True positive rate",
             title="Indexed-print diagnostic\nCandidate pairs in the 30-name shortlist")
    axes.legend(loc="lower right")
    figure.savefig(output_path, format="svg")


def main(output_path, diagnostic=False):
    if output_path.exists():
        raise FileExistsError(f"Frozen final report already exists: {output_path}")
    roc_path = output_path.with_suffix(".svg").with_name(f"{output_path.stem}-roc.svg")
    if diagnostic and roc_path.exists():
        raise FileExistsError(f"Diagnostic ROC figure already exists: {roc_path}")
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if diagnostic else None
    cv2.setNumThreads(1)
    queries, references, images, reserved, views = partition()
    if previous and any(previous["splits"][split]["query_prints"] != [vars(row) for row in queries[split]]
                        or previous["splits"][split]["gallery_prints"] != len(references[split][0]) for split in SPLITS):
        raise ValueError("The diagnostic requires the same query lists and gallery sizes as the unseen-art report.")
    print({split: (len(queries[split]), len(references[split][0])) for split in SPLITS}, flush=True)
    print("Building training pairs…", flush=True)
    x, y = [], []
    for row in queries["train"]:
        for vector in views[row.id].values():
            names, features = shortlist(vector, *references["train"], row.name, training=True)
            x.append(features)
            y.append(np.array([name == row.name for name in names]))
    x_matrix, y_vector = np.concatenate(x), np.concatenate(y)
    dev = evaluate_samples(rendered_samples(queries["dev"], images, SEED + 10_000), references["dev"])
    models = {
        "logistic": LogisticRegression(C=1, class_weight="balanced", max_iter=300, random_state=SEED),
        "histogram_boosting": HistGradientBoostingClassifier(
            max_iter=100, max_leaf_nodes=15, min_samples_leaf=25, l2_regularization=2,
            class_weight="balanced", early_stopping=False, random_state=SEED),
    }
    fit_seconds = {}
    dev_scores = {"existing_score": summarize(rank_cases(dev))}
    dev_rankings = {}
    for name, model in models.items():
        start = perf_counter()
        model.fit(x_matrix, y_vector)
        fit_seconds[name] = round(perf_counter() - start, 3)
        dev_rankings[name] = list(rank_cases(dev, model))
        dev_scores[name] = summarize(dev_rankings[name])
    selected = previous["selected"] if previous else max(models, key=lambda name: tuple(
        dev_scores[name]["overall"][metric] for metric in ("top1", "top5")))
    labels, probabilities = pair_results(dev_rankings[selected])
    threshold = previous["pair_threshold"] if previous else max(
        np.linspace(.05, .95, 91), key=lambda value: balanced_accuracy_score(labels, probabilities >= value))
    dev_scores[selected] = summarize(dev_rankings[selected], threshold)
    print(f"Development-selected model: {selected}. Evaluating the frozen final partition…", flush=True)
    reference = references["final"]
    indexed_prints = 0
    if diagnostic:
        records, descriptors, indexed_prints = indexed_reference(reference, queries["final"])
        reference = records, descriptors
    final = evaluate_samples(rendered_samples(queries["final"], images, SEED + 20_000), reference)
    final_rankings = list(rank_cases(final, models[selected]))
    final_scores = {"existing_score": summarize(rank_cases(final)),
                    selected: summarize(final_rankings, threshold)}
    report = {
        "seed": SEED,
        "protocol": {
            "input": "Local Scryfall 52-byte art descriptors for training and local raw printing images for evaluation.",
            "identity_split": "Frozen synthetic-board dev/final names first, then name-hash buckets 40% train / 20% dev / 40% final.",
            "art_split": "Exact metadata illustration IDs required. Cross-name illustrations excluded. All query art withheld from that split's gallery, and no print, illustration, or name overlaps across splits.",
            "reservations": "Historical 10-image and 111-printing holdouts and frozen synthetic board IDs excluded from model fitting and all galleries. Known artwork for those IDs also excluded from fitting.",
            "train": "At most two query artworks per sampled name, four existing clean/table/hard/extreme views each. Only complete cached boards with all neighboring print IDs and artwork in train were used. Positives outside the shortlist added only during fitting.",
            "evaluation": "Up to three known-art printings per frozen name, preferring the exact frozen ID when available. One clean and nine rendered variants per print using existing synthetic boards and ground-truth quads with jitter.",
            "baseline": "Current clean descriptor weights with best print per name. Supervised models rerank its first 30 unique names. OCR and the production fallback stages are outside the benchmark.",
            "latency": "Per-query gallery retrieval and ranking, excluding image render and query descriptor generation.",
            "model_selection": "Development top-1, then top-5. Pair threshold set on development balanced accuracy.",
            "pair_confusion": "Rows are actual negative and positive. Columns are predicted negative and positive.",
        },
        "splits": {
            split: {
                "gallery_prints": len(references[split][0]),
                "gallery_names": len({row.name for row in references[split][0]}),
                "query_prints": [vars(row) for row in queries[split]],
                "query_names": len({row.name for row in queries[split]}),
            }
            for split in SPLITS
        },
        "reserved_prints": len(reserved),
        "verified_cached_prints": len(views),
        "train_queries": len(x),
        "training_pairs": len(y_vector),
        "positive_training_pairs": int(y_vector.sum()),
        "fit_seconds": fit_seconds,
        "selected": selected,
        "pair_threshold": round(float(threshold), 5),
        "dev": dev_scores,
        "final": final_scores,
    }
    if diagnostic:
        report["diagnostic"] = {
            "change": "Added each available exact-print clean descriptor to the final gallery only. Model and development decision threshold frozen to the unseen-art evaluation.",
            "indexed_final_prints": indexed_prints,
            "gallery_prints": len(reference[0]),
        }
        plot_pairs(final, final_rankings, selected, roc_path)
    with output_path.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write("\n")
    print(json.dumps({name: metrics["overall"] for name, metrics in final_scores.items()}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Use a new result path for a reproduction.")
    parser.add_argument("--indexed-art-diagnostic", action="store_true",
                        help="Repeat the frozen model with the clean indexed copies in the final gallery.")
    args = parser.parse_args()
    output = (args.output or (INDEXED_OUTPUT if args.indexed_art_diagnostic else OUTPUT)).resolve()
    if not output.is_relative_to(ROOT):
        parser.error("The report path must be in the repository.")
    with threadpool_limits(limits=1):
        main(output, diagnostic=args.indexed_art_diagnostic)
