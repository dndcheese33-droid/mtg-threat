"""Replay indexed board and crop matching on larger galleries and repeated cards."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from PIL import Image
from threadpoolctl import threadpool_limits

from art_match import LOCAL, ROOT
from crop_landmark_identity import CropLandmarkIdentity
from feature_board_evidence import FeatureBoardEvidence
from feature_board_locator import CARD, SIZE, FeatureBoardLocator
from indexed_feature_scanner import IndexedBoardLocator, IndexedCropIdentity, LandmarkGallery
from joint_scanner_trial import DEV_SEED, PROFILES, TEST_SEED, appearance, camera_texture, render_trial_frame
from robust_joint_identity import PartIdentityIndex
from scanner_benchmark import Prediction, score
from train_board_detector import split_prints, visible_boxes


SEEDS = {"fixed": (DEV_SEED, TEST_SEED), "repeat": (843019, 253031), "broad": (340111, 426589)}
COUNTS = ("visible", "detected", "false_boxes", "reference_guided_top1",
          "pipeline_top1", "pipeline_top5", "oracle_top1", "oracle_top5")
CODE = ("benchmark_indexed_scanner.py", "indexed_feature_scanner.py", "feature_board_locator.py",
        "feature_board_evidence.py", "feature_board_ownership.py", "crop_landmark_identity.py",
        "joint_scanner_trial.py", "augment_art.py", "robust_joint_identity.py", "scanner_benchmark.py",
        "train_board_detector.py")


def clean_references():
    for printing, name, vector in json.loads(LOCAL.read_text(encoding="utf8")):
        path = ROOT / "data/card-images" / f"{printing}.jpg"
        if path.is_file():
            yield printing, name, None, vector[:64], path
    folder = ROOT / ".cache/hf-mtg-identity-sample"
    manifest = folder / "manifest.json"
    if manifest.is_file():
        for row in json.loads(manifest.read_text(encoding="utf8")):
            printing, name = row["id"], row["name"]
            path = folder / f"{printing}.jpg"
            if path.is_file():
                yield printing, name, None, None, path


def catalog(parts, split, mode, count, query_count):
    queries = list(parts[split])
    if mode == "fixed":
        return queries, queries
    fixture_names = {row[1] for group in parts.values() for row in group}
    reserved = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf8"))
    fixture_names.update(name for kind in ("dev", "final") for _, name in reserved[kind])
    fixture_names.update(item["name"] for item in json.loads((ROOT / "data/test-labels.json").read_text(encoding="utf8")))
    fresh = {}
    for item in clean_references():
        if item[1] not in fixture_names:
            fresh.setdefault(item[0], item)
    pool = list(fresh.values())
    order = np.random.default_rng(511073).permutation(len(pool))
    decoys = []
    used = {row[1] for row in queries}
    target_half = 0 if split == "dev" else 1
    for index in order:
        row = pool[index]
        name = row[1]
        group = hashlib.sha256(name.casefold().encode()).digest()[0] % 2
        if len(queries) < query_count and group == target_half and name not in used:
            queries.append(row)
            used.add(name)
        else:
            decoys.append(row)
    queries = queries[:count]
    records = queries + decoys[:count - len(queries)]
    if len(records) < count:
        raise ValueError(f"Need {count} clean references, found {len(records)}")
    return queries, records


def fanned_frame(records, seed):
    rng = np.random.default_rng(seed)
    width, height = int(rng.integers(96, 145)), 168
    shape = (286, 580, 3)
    first = records[seed % len(records)]
    second = records[(seed + 1) % len(records)]
    cards = [first] * 4 if seed % 2 else [first, first, second, first]
    frame = np.uint8(np.clip(rng.integers(20, 150) + rng.normal(0, 8, shape[:2] + (1,)), 0, 255))
    frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2RGB)
    quads = []
    position = width * .65
    base = np.float32([[-width / 2, -height / 2], [width / 2, -height / 2],
                       [width / 2, height / 2], [-width / 2, height / 2]])
    for i, (_, _, *_, path) in enumerate(cards):
        with Image.open(path) as image:
            pixels = np.asarray(appearance(image.convert("RGB"), rng, "partial"))
        sleeve = np.full_like(pixels, 32)
        sleeve[7:-7, 7:-7] = cv2.resize(pixels, (146, 210))
        angle = np.deg2rad((i - 1.5) * rng.uniform(-25, 25))
        rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
        quad = np.float32(base @ rotation + [position, 118 + i * 10] + rng.uniform(-6, 6, (4, 2)))
        position += width * rng.uniform(.46, .69)
        warp = cv2.getPerspectiveTransform(CARD, quad)
        warped = cv2.warpPerspective(sleeve, warp, (shape[1], shape[0]))
        mask = cv2.fillConvexPoly(np.zeros(shape[:2], np.uint8), np.int32(quad), 1).astype(bool)
        frame[mask] = warped[mask]
        quads.append(quad)
    frame = cv2.GaussianBlur(frame, (0, 0), rng.uniform(.7, 2.15))
    frame = Image.fromarray(camera_texture(frame, quads, rng, "mixed"))
    return frame, cards, quads, CARD, rng


def fixture(records, mode, seed, offset):
    if mode == "repeat":
        if offset % 2:
            return fanned_frame(records, seed)
        first = records[(seed // 2) % len(records)]
        second = records[(seed // 2 + 1) % len(records)]
        records = [first] * 3 + [second] * 2
    return render_trial_frame(records, seed, PROFILES[offset % len(PROFILES)])


def evaluated(frame, cards, quads, square, rng, locate, rank):
    eligible = visible_boxes(quads, frame.size, with_indices=True)
    truth = [(cards[i][1], tuple(box)) for i, box in eligible]
    start = perf_counter()
    candidates = locate(frame)
    detector_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    results = [Prediction(item["bbox"], rank(item["image"])) for item in candidates]
    identity_ms = (perf_counter() - start) * 1000
    direct = [Prediction(item["bbox"], (item["name"],)) for item in candidates]
    oracle_top1, oracle_top5 = 0, 0
    for i, _ in eligible:
        noisy = (quads[i] + rng.uniform(-2.5, 2.5, (4, 2))).astype(np.float32)
        pixels = cv2.warpPerspective(np.asarray(frame), cv2.getPerspectiveTransform(noisy, square), SIZE)
        names = rank(Image.fromarray(pixels))
        name = cards[i][1]
        oracle_top1 += names[:1] == (name,)
        oracle_top5 += name in names
    return {
        **score(truth, results), "reference_guided_top1": score(truth, direct)["pipeline_top1"],
        "oracle_top1": oracle_top1, "oracle_top5": oracle_top5,
        "detector_ms": round(detector_ms, 3), "identity_ms": round(identity_ms, 3),
        "end_to_end_ms": round(detector_ms + identity_ms, 3),
    }


def matcher(records, arm, shortlist):
    if arm == "v5":
        locator = FeatureBoardLocator(records, appearance_floor=.62, suppress_nested_names=True)
        evidence = FeatureBoardEvidence(locator.references)
        identity = CropLandmarkIdentity(PartIdentityIndex(records, centered=True), locator)
        return lambda frame: [item for item in locator.locate(frame) if evidence.accepts(item)], identity.rank_names
    gallery = LandmarkGallery(records)
    instances = 1 if arm == "single-fit" else 4
    candidates = None if arm == "all-prints" else shortlist
    locate = IndexedBoardLocator(gallery, shortlist=candidates, max_instances=instances).locate
    return locate, IndexedCropIdentity(gallery).rank_names


def benchmark(args):
    code_hashes = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in CODE}
    start = perf_counter()
    queries, records = catalog(split_prints(), args.split, args.mode, args.gallery, args.queries)
    gallery_hash = hashlib.sha256()
    for printing, name, *_, path in records:
        gallery_hash.update(json.dumps((printing, name)).encode("utf8"))
        gallery_hash.update(hashlib.sha256(path.read_bytes()).digest())
    locate, rank = matcher(records, args.arm, args.shortlist)
    setup_ms = (perf_counter() - start) * 1000
    seed = SEEDS[args.mode][args.split == "test"]
    rows = []
    seen = set()
    for offset in range(args.offset, args.offset + args.boards):
        frame, cards, quads, square, rng = fixture(queries, args.mode, seed + offset, offset)
        result = evaluated(frame, cards, quads, square, rng, locate, rank)
        rows.append({"seed": seed + offset, **result})
        seen.update(cards[i][1] for i, _ in visible_boxes(quads, frame.size, with_indices=True))
        print(f"{args.split} board {len(rows)}/{args.boards}: {result['detected']}/{result['visible']} boxes, "
              f"{result['pipeline_top1']} pipeline names, {result['oracle_top1']} planted names, "
              f"{result['false_boxes']} extra, {result['end_to_end_ms']:.0f} ms", flush=True)
    return {
        "split": args.split, "mode": args.mode, "arm": args.arm, "boards": len(rows), "offset": args.offset,
        "seed": seed + args.offset, "references": len(records), "reference_names": len({row[1] for row in records}),
        "query_names": len(seen), "planned_query_printings": len(queries), "shortlist": args.shortlist,
        "scope": "Simulated boards with clean print references and additional distractors. Crop naming receives no board hypothesis.",
        "code_sha256": code_hashes, "gallery_sha256": gallery_hash.hexdigest(),
        "setup_ms": round(setup_ms, 3),
        **{key: sum(row[key] for row in rows) for key in COUNTS},
        **{f"median_{key}": round(float(np.median([row[key] for row in rows])), 3)
           for key in ("detector_ms", "identity_ms", "end_to_end_ms")},
        "scenes": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--mode", choices=SEEDS, default="fixed")
    parser.add_argument("--arm", choices=("v5", "single-fit", "all-prints", "indexed"), default="indexed")
    parser.add_argument("--boards", type=int, default=12)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--gallery", type=int, default=192)
    parser.add_argument("--queries", type=int, default=32)
    parser.add_argument("--shortlist", type=int, default=24)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("This evaluation report already exists")
    if args.offset < 0 or args.boards < 1 or args.gallery < 1 or args.queries < 1 or args.shortlist < 1:
        parser.error("Provide valid offsets, counts and shortlist size")
    cv2.setNumThreads(1)
    cv2.setRNGSeed(55)
    report = benchmark(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key not in ("scenes", "code_sha256")}), flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
