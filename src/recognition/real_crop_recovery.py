"""Replay an offline second artwork search around uncertain card corners."""

import argparse
from collections import defaultdict
import hashlib
from itertools import islice, product
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image
from threadpoolctl import threadpool_limits

import recognize
from art_match import INDEX, LOCAL, POPCOUNT, ROOT, _load, descriptor
from run_feature_scanner_challenges import run_benchmark


UNIT = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
SIZE = (160, 224)
DIMENSIONS = np.float32(SIZE) - 1
DESTINATION = UNIT * DIMENSIONS
MIN_SCORE, MIN_GAP = .80, .025
WORK = ROOT / ".cache/real-crop-recovery"


def rectify(frame, corners):
    matrix = cv2.getPerspectiveTransform(corners, DESTINATION)
    return Image.fromarray(cv2.warpPerspective(frame, matrix, SIZE))


def alternate_quads(corners):
    """Sample shifts and scales symmetrically in the card's own coordinates."""
    projection = cv2.getPerspectiveTransform(UNIT, corners)
    for step, scales, penalty in ((.083, (1.,), .012), (.062, (.87, 1.14), .029)):
        for dx, dy in product((-step, 0., step), repeat=2):
            if dx or dy:
                for scale in scales:
                    shifted = np.float32(.5 + (UNIT - .5) * scale + [dx, dy])
                    yield cv2.perspectiveTransform(shifted[None], projection)[0], penalty
    for scale in (.85, 1.17):
        scaled = np.float32(.5 + (UNIT - .5) * scale)
        yield cv2.perspectiveTransform(scaled[None], projection)[0], .02


def boundary_lines(patch, offset):
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    lines = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(gray)[0]
    if lines is None:
        return defaultdict(list)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), .6), 30, 105)
    distance = cv2.distanceTransform(255 - edges, cv2.DIST_L2, 3)
    candidates = defaultdict(list)
    for line in lines.reshape(-1, 2, 2) - offset:
        delta = line[1] - line[0]
        along = int(abs(delta[0]) < abs(delta[1]))
        across = 1 - along
        coverage = abs(delta[along]) / DIMENSIONS[along]
        if coverage < .33:
            continue
        slope = float(delta[across] / delta[along])
        if abs(slope) > .29:
            continue
        intercept = float(line[0, across] - slope * line[0, along])
        midpoint = (intercept + slope * DIMENSIONS[along] * .5) / DIMENSIONS[across]
        side = round(midpoint)
        drift = abs(midpoint - side)
        if side not in (0, 1) or drift >= .23:
            continue
        coords = np.empty((2, 28))
        coords[along] = DIMENSIONS[along] * np.linspace(.15, .85, 28)
        coords[across] = slope * coords[along] + intercept
        x, y = np.rint(coords.T + offset).astype(int).T
        inside = (x >= 0) & (x < patch.shape[1]) & (y >= 0) & (y < patch.shape[0])
        if np.any(inside):
            support = float((distance[y[inside], x[inside]] < 2).mean())
            if support > .30:
                candidates[along, side].append((support + .3 * coverage - drift * .7, slope, intercept))
    return candidates


def outline_quads(frame, corners):
    """Find long supported edges near the supplied card outline."""
    offset = DIMENSIONS * .25
    warp = cv2.getPerspectiveTransform(corners, DESTINATION + offset)
    size = tuple(map(int, 1 + DIMENSIONS * 1.5))
    lines = boundary_lines(cv2.warpPerspective(frame, warp, size), offset)
    if len(lines) != 4:
        return
    by_side = [sorted(lines[key], reverse=True)[:3] for key in ((0, 0), (0, 1), (1, 0), (1, 1))]
    hypotheses = []
    for top, bottom, left, right in product(*by_side):
        points = []
        for horizontal, vertical in ((top, left), (top, right), (bottom, right), (bottom, left)):
            _, m1, b1 = horizontal
            _, m2, b2 = vertical
            x = (b2 + m2 * b1) / (1 - m1 * m2)
            points.append([x, m1 * x + b1])
        quad = np.float32(points)
        if not cv2.isContourConvex(quad) or np.any(abs((quad - DESTINATION) / DIMENSIONS) > .32):
            continue
        area_ratio = cv2.contourArea(quad) / float(np.prod(DIMENSIONS))
        if .67 <= area_ratio <= 1.45:
            hypotheses.append((sum(line[0] for line in (top, bottom, left, right)), quad))
    seen = []
    inverse = np.linalg.inv(warp)
    for _, quad in sorted(hypotheses, key=lambda hypothesis: -hypothesis[0]):
        if any(np.max(np.abs(quad - prior)) < 4 for prior in seen):
            continue
        seen.append(quad)
        yield cv2.perspectiveTransform((quad + offset)[None], inverse)[0], .012
        if len(seen) >= 5:
            return


class ArtworkGallery:
    """Search the existing 52-byte reference descriptors in both orientations."""

    def __init__(self):
        self.ids, self.names, self.rows = _load((LOCAL.stat().st_mtime_ns, INDEX.stat().st_mtime_ns), False)
        self.art = np.ascontiguousarray(self.rows[:, :32]).view(np.uint64)
        self.whole = np.ascontiguousarray(self.rows[:, 32:40]).view(np.uint64).ravel()
        self.hist = self.rows[:, 40:].astype(np.int16)

    def scores(self, image):
        best = np.zeros(len(self.ids))
        for view in (image, image.transpose(Image.Transpose.ROTATE_180)):
            query = np.frombuffer(descriptor(view), np.uint8)
            if hasattr(np, "bitwise_count"):
                words = query[:40].view(np.uint64)
                art = np.bitwise_count(self.art ^ words[:4]).sum(axis=1) / 256
                whole = np.bitwise_count(self.whole ^ words[4]) / 64
            else:
                distances = POPCOUNT[self.rows[:, :40] ^ query[:40]]
                art = distances[:, :32].sum(axis=1) / 256
                whole = distances[:, 32:].sum(axis=1) / 64
            color = np.abs(self.hist - query[40:]).sum(axis=1) / 1530
            np.maximum(best, 1 - .62 * art - .23 * whole - .15 * color, out=best)
        return best

    def leaders(self, scores, count=2):
        # Remove every printing of each winning name before choosing another.
        remaining = scores.copy()
        names = np.asarray(self.names, dtype=object)
        for _ in range(count):
            winner = int(remaining.argmax())
            if remaining[winner] < 0:
                break
            name = self.names[winner]
            yield name, self.ids[winner], float(remaining[winner])
            remaining[names == name] = -1.


def compare(frame, corners, gallery):
    crop = rectify(frame, corners)
    start = perf_counter()
    with patch.object(recognize, "_read_title", return_value=("", 0.)):
        standard = recognize.rank_image(crop)
    baseline_ms = 1000 * (perf_counter() - start)
    original = [entry["name"] for entry in standard["candidates"]]
    selected = original
    start = perf_counter()
    promoted_print = None
    hypotheses = 0
    if not standard["name"]:
        scores = gallery.scores(crop)
        for quad, penalty in (*outline_quads(frame, corners), *alternate_quads(corners)):
            hypotheses += 1
            np.maximum(scores, gallery.scores(rectify(frame, quad)) - penalty, out=scores)
        first, second = list(gallery.leaders(scores))
        if first[2] >= MIN_SCORE and first[2] - second[2] >= MIN_GAP:
            selected = list(dict.fromkeys([first[0], *original]))[:5]
            promoted_print = first[1]
    additional_ms = 1000 * (perf_counter() - start)
    return {"standard": original, "recovered": selected, "confirmed": standard["name"],
            "promoted_print": promoted_print, "hypotheses": hypotheses,
            "standard_ms": round(baseline_ms, 3),
            "recovered_ms": round(baseline_ms + additional_ms, 3)}


def sources(suite):
    # Reuse the browser replay's fixed image selection, JPEG render and corner errors.
    sys.path.insert(0, str(ROOT / "tests"))
    from check_imperfect_crops import board, fixtures, solring_cases

    if suite == "solring":
        yield from solring_cases(ROOT / ".cache/hf-solring-eval")
    else:
        yield from (board(name, path, 4210 + i) for i, (name, path) in enumerate(fixtures("dev")))


def sample(data, gallery):
    from base64 import b64decode

    encoded = np.frombuffer(b64decode(data["image"].split(",", 1)[1]), np.uint8)
    frame = cv2.cvtColor(cv2.imdecode(encoded, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    scale = np.float32(frame.shape[1::-1])
    return [{"name": data["name"], "file": data["file"], "printing": data.get("printing"),
             "mode": mode, **compare(frame, np.float32(quad) * scale, gallery)}
            for mode, quad in data["quads"].items()]


def summarize(rows):
    result = {}
    for mode in ("clean", "perturbed", *sorted({row["mode"] for row in rows} - {"clean"})):
        subset = [row for row in rows if row["mode"] == mode or (mode == "perturbed" and row["mode"] != "clean")]
        if not subset:
            continue
        result[mode] = {"cases": len(subset), "promoted": sum(bool(row["promoted_print"]) for row in subset)}
        for arm in ("standard", "recovered"):
            result[mode][arm] = {
                "top1": sum(row[arm][:1] == [row["name"]] for row in subset),
                "top5": sum(row["name"] in row[arm] for row in subset),
                "median_ms": round(median(row[f"{arm}_ms"] for row in subset), 3),
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("dev", "solring"), required=True)
    parser.add_argument("--fixture-index", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, default=WORK / "replay.json")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    if args.fixture_index is not None:
        entry = next(islice(sources(args.suite), args.fixture_index, None))
        print(json.dumps(sample(entry, ArtworkGallery())), flush=True)
        return
    if args.output.exists():
        parser.error("Choose an unused report path")
    WORK.mkdir(parents=True, exist_ok=True)
    rows, skipped = [], []
    for i, data in enumerate(sources(args.suite)):
        log = WORK / f"{args.suite}-{i:02d}.log"
        command = [sys.executable, __file__, "--suite", args.suite, "--fixture-index", str(i)]
        try:
            status = run_benchmark(command, log)
            if status:
                skipped.append({"index": i, "reason": f"exit {status}", "log": log.name})
                continue
            entries = json.loads(log.read_text(encoding="utf8"))
        except subprocess.TimeoutExpired:
            skipped.append({"index": i, "reason": "60-second limit", "log": log.name})
            print(f"Skipped fixture {i}: reached the 60-second limit", flush=True)
            continue
        rows.extend(entries)
        print(f"{args.suite} fixture {i}: {data['name']} · {len(entries)} views", flush=True)
    payload = {
        "suite": args.suite,
        "scope": "Offline Python artwork replay with OCR disabled. Both arms use the existing name gallery. "
                 "The rescue changes suggestions only and keeps the original confirmed result.",
        "fixtures": len({row["file"] for row in rows}),
        "gallery_printings": len(ArtworkGallery().ids),
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "metrics": summarize(rows),
        "skipped": skipped,
        "cases": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as report:
        json.dump(payload, report, indent=2)
        report.write("\n")
    print(json.dumps(payload["metrics"], indent=2), flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
