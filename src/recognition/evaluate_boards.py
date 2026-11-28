"""Score deterministic synthetic board fixtures or locally labeled real photos."""

import argparse
import csv
import json
import math
from pathlib import Path
import re
import time

import cv2
import numpy as np
from PIL import Image

from art_match import ROOT
from detect_cards import detect_cards
from recognize import HASH_DB, identify_image, rank_image

WIDTHS = (80, 120, 200)
LABELS = ROOT / "real_photos/labels.csv"


def recognize_board(image, excluded=(), seed_only=False, legacy_references=None):
    results = []
    for hit in detect_cards(image):
        if hit["detected"]:
            if legacy_references is None:
                ranked = rank_image(hit["image"], exclude_prints=excluded, seed_only=seed_only) or {}
            else:
                try:
                    ranked = identify_image(hit["image"], prewarped=True, database_entries=legacy_references)
                except LookupError:
                    ranked = {}
            results.append((hit["bbox"], ranked.get("name"), [c["name"] for c in ranked.get("candidates", [])]))
    return results


def iou(left, right):
    x, y, w, h = left
    a, b, c, d = right
    overlap = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
    return overlap / (w * h + c * d - overlap)


def assigned(expected, found, compare, threshold=0):
    matched = {}
    def augment(i, seen):
        for j, item in enumerate(found):
            if j in seen or compare(expected[i], item) <= threshold:
                continue
            seen.add(j)
            if j not in matched or augment(matched[j], seen):
                matched[j] = i
                return True
        return False
    for i in range(len(expected)):
        augment(i, set())
    return [(expected[i], found[j]) for j, i in matched.items()]


def synthetic(prints, width, seed, wide=False, photometric=None):
    rng = np.random.default_rng(seed)
    canvas_w, canvas_h = (960, 540) if wide else (width * 4, width * 3)
    offset = np.array([(canvas_w - width * 4) / 2, (canvas_h - width * 3) / 2])
    base = np.array([(38, 60, 54), (170, 153, 120), (42, 42, 82)][seed % 3])
    noise = rng.normal(0, 5, (canvas_h, canvas_w, 1))
    pixels = np.clip(base + noise, 0, 255).astype("uint8")
    expected = []
    height = int(width * 1.4)
    overlap = rng.uniform(.15, .30)
    for i, (id_, name, *_) in enumerate(prints):
        path = ROOT / "data/card-images" / f"{id_}.jpg"
        rgb = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
        if photometric is not None:
            rgb = photometric(rgb, i)
        center = np.array([width * (1.3 + i * (1 - overlap)), height * (.92 + .18 * i)]) + offset
        theta = rng.uniform(-.16, .16)
        rotate = np.array([[math.cos(theta), -math.sin(theta)], [math.sin(theta), math.cos(theta)]])
        quad = np.array([[-width/2, -height/2], [width/2, -height/2], [width/2, height/2], [-width/2, height/2]])
        quad = (quad @ rotate + center + rng.uniform(-.06, .06, (4, 2)) * width).astype("float32")
        h, w = rgb.shape[:2]
        matrix = cv2.getPerspectiveTransform(np.float32([[0, 0], [w-1, 0], [w-1, h-1], [0, h-1]]), quad)
        layer = cv2.warpPerspective(rgb, matrix, (canvas_w, canvas_h))
        mask = cv2.fillConvexPoly(np.zeros((canvas_h, canvas_w), np.uint8), quad.astype(np.int32), 255).astype(bool)
        pixels[mask] = layer[mask]
        x, y, w, h = cv2.boundingRect(quad)
        expected.append(([x/canvas_w, y/canvas_h, w/canvas_w, h/canvas_h], name))
    glow = np.zeros((canvas_h, canvas_w), dtype=np.float32)
    cv2.ellipse(glow, (int(width * 1.55 + offset[0]), int(width * .8 + offset[1])), (int(width * .48), int(width * .15)), 20, 0, 360, .65, -1)
    glow = cv2.GaussianBlur(glow, (0, 0), width * .09)[..., None]
    pixels = (pixels * (1-glow) + 255 * glow).astype(np.uint8)
    return Image.fromarray(cv2.GaussianBlur(pixels, (3, 3), .55)), expected


def synthetic_report(split, legacy=False, wide=False, seed_only=True):
    split_file = ROOT / "tests/synthetic_board_split.json"
    frozen = json.loads(split_file.read_text(encoding="utf-8"))
    offset = 0 if split == "dev" else 12
    excluded = set(frozen["exclude_reference_ids"])
    fixtures = frozen[split]
    references = None
    if legacy:
        references = [row for row in json.loads(HASH_DB.read_text(encoding="utf-8"))
                      if row["scryfall_id"] not in excluded]
    output = []
    for width in WIDTHS:
        start = time.perf_counter()
        total = detected = top1 = top5 = proposed = 0
        for i in range(0, 12, 2):
            prints = fixtures[i:i+2]
            frame, expected = synthetic(prints, width, 1743 + offset + i, wide)
            found = recognize_board(frame, excluded, seed_only=seed_only, legacy_references=references)
            pairs = assigned(expected, found, lambda truth, hit: iou(truth[0], hit[0]), .40)
            total += len(expected)
            proposed += len(found)
            detected += len(pairs)
            top1 += sum(truth[1] == hit[1] for truth, hit in pairs)
            top5 += sum(truth[1] in hit[2] for truth, hit in pairs)
        result = dict(width_px=width, cards=total, proposals=proposed, detected=detected, top1=top1, top5=top5,
                      board_mean_ms=round((time.perf_counter() - start) * 1000 / 6, 1))
        output.append(result)
        print(result, flush=True)
    return output


def real_result(path, expected, seed_only=False):
    with Image.open(path) as image:
        found = recognize_board(image, seed_only=seed_only)
    return {
        "detected": len(found), "named": sum(bool(hit[1]) for hit in found),
        "candidate_regions": sum(bool(hit[2]) for hit in found),
        "labeled": len(expected),
        "top1": len(assigned(expected, found, lambda truth, hit: truth == hit[1])) if expected else None,
        "top5": len(assigned(expected, found, lambda truth, hit: truth in hit[2])) if expected else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "final"))
    parser.add_argument("--version", default="art-v1")
    parser.add_argument("--image", type=Path)
    parser.add_argument("--wide-frame", action="store_true", help="Place the same sized cards in a fixed 960x540 frame")
    parser.add_argument("--full-reference", action="store_true", help="Use the completed artwork snapshot on synthetic boards")
    parser.add_argument("--legacy", action="store_true", help="Use the old OCR-first matching path on synthetic boards")
    parser.add_argument("--seed-only", action="store_true", help="Use the frozen local seed index for a real-photo comparison")
    parser.add_argument("--cards", help="Pipe-separated ground-truth names")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.version):
        parser.error("Use a safe model version name")
    if args.split:
        if args.full_reference:
            from art_index_status import summary
            if not summary()["complete"]:
                parser.error("--full-reference requires the verified completed artwork snapshot")
        report = ROOT / "results" / f"synthetic-board-{args.version}-{args.split}.json"
        with report.open("x" if args.split == "final" else "w", encoding="utf-8") as output:
            json.dump(synthetic_report(args.split, args.legacy, args.wide_frame, seed_only=not args.full_reference), output, indent=2)
    elif args.image:
        path = args.image.resolve()
        path.relative_to(ROOT)
        print(json.dumps(real_result(path, [name.strip() for name in args.cards.split("|")] if args.cards else [], args.seed_only)))
    else:
        with LABELS.open(newline="", encoding="utf-8-sig") as labels:
            for row in csv.DictReader(labels):
                path = (LABELS.parent / row["filename"]).resolve()
                path.relative_to(LABELS.parent)
                expected = [name.strip() for name in row["card names"].split("|") if name.strip()]
                print(row["filename"], real_result(path, expected, args.seed_only))


if __name__ == "__main__":
    main()
