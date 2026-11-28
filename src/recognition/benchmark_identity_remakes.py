"""Train crop-robust CNN and local-feature rerankers against compact artwork scoring."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from art_match import POPCOUNT, ROOT, descriptor
from export_experimental_scans import MODEL, cnn, references


WORK = ROOT / ".cache/identity-remakes-v1"
ART = slice(32, 120)
MODELS = {"cnn": (0, 1), "parts": (0, 2, 3)}
QUADS = {
    "clean": [[0, 0], [1, 0], [1, 1], [0, 1]],
    "offset": [[.07, -.065], [1.07, -.065], [1.07, .935], [.07, .935]],
    "asymmetric": [[.12, -.05], [.98, .10], [.89, 1.04], [-.045, .93]],
    "outward": [[-.095, -.07], [1.095, -.07], [1.095, 1.07], [-.095, 1.07]],
    "covered": [[0, 0], [1, 0], [1, 1], [0, 1]],
}


def read(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB").resize((160, 224), Image.Resampling.BILINEAR))


def transform(image, mode):
    height, width = image.shape[:2]
    target = np.float32(QUADS["clean"]) * np.float32([width - 1, height - 1])
    source = np.float32(QUADS[mode]) * np.float32([width - 1, height - 1])
    crop = cv2.warpPerspective(image, cv2.getPerspectiveTransform(source, target), (width, height),
                               borderValue=(72, 89, 68))
    if mode == "covered":
        crop[:72, :105] = (72, 89, 68)
    if mode != "clean":
        crop = cv2.GaussianBlur(crop, (3, 3), .6)
    return crop


def local_features(sift, image):
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    points, features = sift.detectAndCompute(gray, None)
    return np.float32([point.pt for point in points]), features


def section_evidence(query, reference, matcher):
    query_points, query_features = query
    ref_points, ref_features = reference
    if query_features is None or ref_features is None or min(len(query_features), len(ref_features)) < 4:
        return 0., 0.
    pairs = matcher.knnMatch(query_features, ref_features, k=2)
    matches = [first for first, second in pairs if first.distance < .76 * second.distance]
    if len(matches) < 4:
        return 0., 0.
    source = np.float32([query_points[match.queryIdx] for match in matches])
    target = np.float32([ref_points[match.trainIdx] for match in matches])
    _, inliers = cv2.estimateAffinePartial2D(source, target, method=cv2.RANSAC,
                                            ransacReprojThreshold=3.5, maxIters=250)
    if inliers is None:
        return 0., 0.
    inlier_mask = inliers.ravel() != 0
    matched = source[inlier_mask]
    # A shared mana symbol or logo is weaker evidence than agreement spread
    # across several distinct sections of the card.
    sections = len(set(np.minimum(3, np.floor(matched[:, 1] / 56)).astype(int)))
    return min(1., len(matched) / 24), sections / 4


def hash_scores(image, gallery):
    query = np.frombuffer(descriptor(Image.fromarray(image)), np.uint8)
    different = POPCOUNT[gallery[:, :40] ^ query[:40]]
    hist = np.abs(gallery[:, 40:].astype(np.int16) - query[40:]).sum(axis=1)
    return 1 - .62 * different[:, :32].sum(axis=1) / 256 - .23 * different[:, 32:].sum(axis=1) / 64 - .15 * hist / 1530


def reference_source(public):
    rows = {printing: (printing, name, path) for printing, name, path in references()}
    if public:
        folder = ROOT / ".cache/hf-mtg-identity-sample"
        for entry in json.loads((folder / "manifest.json").read_text(encoding="utf8")):
            printing = entry["id"]
            rows.setdefault(printing, (printing, entry["name"], folder / f"{printing}.jpg"))
    return sorted(rows.values())


def prepare(required, algorithm, public):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(MODEL), sess_options=opts, providers=["CPUExecutionProvider"])
    detector = (cv2.SIFT_create(nfeatures=200) if algorithm == "sift"
                else cv2.ORB_create(nfeatures=240, edgeThreshold=15, fastThreshold=9))
    rows = []
    seen = defaultdict(int)
    for printing, name, path in reference_source(public):
        if printing not in required and seen[name] >= 4:
            continue
        if printing not in required:
            seen[name] += 1
        image = read(path)
        pil = Image.fromarray(image)
        rows.append((printing, name, path, descriptor(pil), cnn(pil, session), local_features(detector, image)))
    if not rows:
        raise ValueError("No local reference images")
    hashes = np.frombuffer(b"".join(row[3] for row in rows), np.uint8).reshape(-1, 52)
    embeddings = np.array([row[4] for row in rows])
    matcher = cv2.BFMatcher(cv2.NORM_L2 if algorithm == "sift" else cv2.NORM_HAMMING)
    return rows, hashes, embeddings, session, detector, matcher


def cases(items, gallery):
    rows, hashes, embeddings, session, detector, matcher = gallery
    for printing, name, path in items:
        image = read(path)
        for mode in QUADS:
            start = perf_counter()
            query = transform(image, mode)
            hashes_ranked = hash_scores(query, hashes)
            cnn_scores = embeddings @ cnn(Image.fromarray(query), session)
            local = local_features(detector, query)
            # The experiments can recover a candidate missed by either global
            # strategy, then verify only a bounded number of reference prints.
            shortlist = np.unique(np.r_[np.argsort(hashes_ranked)[-12:], np.argsort(cnn_scores)[-12:]])
            candidates = []
            for index in shortlist:
                support, sections = section_evidence(local, rows[index][5], matcher)
                vector = [float(hashes_ranked[index]), float(cnn_scores[index]), support, sections]
                candidates.append((rows[index][1], vector))
            raw_rank = list(dict.fromkeys(rows[i][1] for i in np.argsort(-hashes_ranked)))
            yield {"printing": printing, "name": name, "view": mode, "candidates": candidates,
                   "baseline": raw_rank[:5], "combined_ms": (perf_counter() - start) * 1000}


def train(samples):
    x = np.array([vector for sample in samples for _, vector in sample["candidates"]])
    y = [name == sample["name"] for sample in samples for name, _ in sample["candidates"]]
    return {key: LogisticRegression(class_weight="balanced", random_state=1119).fit(x[:, columns], y)
            for key, columns in MODELS.items()}


def report(samples, models):
    counts = defaultdict(lambda: defaultdict(lambda: {"top1": 0, "top5": 0, "count": 0}))
    for case in samples:
        names, features = zip(*case["candidates"])
        features = np.asarray(features)
        rankings = {"compact_artwork": case["baseline"]}
        for key, model in models.items():
            scores = model.predict_proba(features[:, MODELS[key]])[:, 1]
            rankings[key] = list(dict.fromkeys(names[i] for i in np.argsort(-scores)))[:5]
        for arm, ranking in rankings.items():
            bucket = counts[case["view"]][arm]
            bucket["count"] += 1
            bucket["top1"] += ranking[0] == case["name"]
            bucket["top5"] += case["name"] in ranking
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=WORK / "report.json")
    parser.add_argument("--features", choices=("sift", "orb"), default="sift")
    parser.add_argument("--public-sample", action="store_true")
    parser.add_argument("--dev-only", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("This frozen report already exists")
    cv2.setNumThreads(1)
    frozen = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf8"))
    gallery = prepare({printing for split in ("dev", "final") for printing, _ in frozen[split]},
                      args.features, args.public_sample)
    paths = {row[0]: row[2] for row in gallery[0]}
    excluded = {name for split in ("dev", "final") for _, name in frozen[split]}
    by_name = {}
    for printing, name, path, *_ in gallery[0]:
        if name not in excluded:
            by_name.setdefault(name, (printing, name, path))
    train_cases = list(cases(list(by_name.values()), gallery))
    models = train(train_cases)
    results = {"protocol": "Same-print reference gallery with synthetic crop errors and formula/fit comparison. "
               "Evaluation identities never train the reranker. Compact Python hash baseline excludes OCR.",
               "training_names": len(by_name), "gallery_printings": len(gallery[0]),
               "local_features": args.features, "public_sample": args.public_sample, "splits": {}}
    for split in (("dev",) if args.dev_only else ("dev", "final")):
        selected = [(printing, name, paths[printing]) for printing, name in frozen[split] if printing in paths]
        evaluation = list(cases(selected, gallery))
        results["splits"][split] = {"metrics": report(evaluation, models), "fixtures": len(selected),
                                    "combined_median_ms": float(np.median([row["combined_ms"] for row in evaluation]))}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
