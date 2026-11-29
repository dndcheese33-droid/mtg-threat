"""Replay box detection on manually labeled board photos without a camera or card names."""

import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from scipy.optimize import linear_sum_assignment

from evaluate_boards import iou


ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache/live_scan"
METRICS = ("complete", "matched", "tight_matches", "partial_regions", "partial_matches", "ignored",
           "unmatched", "proposals")
DETECT = """async ({data, mode, entry = 'detectCardBoxes'}) => {
    document.querySelector('#scan-detector').value = mode;
    const image = new Image();
    image.src = data;
    await image.decode();
    const frame = document.createElement('canvas');
    frame.width = image.naturalWidth;
    frame.height = image.naturalHeight;
    frame.getContext('2d').drawImage(image, 0, 0);
    const start = performance.now();
    const boxes = (await window[entry](frame, {rotated: mode === 'rotated'})).map(box => ({
      bounds: Array.from(box), quad: box.quad || null, branch: box.branch || null
    }));
    return {boxes, ms: performance.now() - start};
}"""


def normalized_labels(photo, category):
    extent = np.float32(photo["size"])
    results = []
    for label, *points in photo[category]:
        quad = np.asarray(points, dtype=np.float32) / extent
        low, high = quad.min(axis=0), quad.max(axis=0)
        results.append({"id": label, "bounds": tuple(low) + tuple(high - low), "quad": quad})
    return results


def assign(labels, predictions, minimum=.50):
    if not labels or not predictions:
        return []
    overlaps = np.asarray([[iou(label["bounds"], proposal["bounds"]) for proposal in predictions]
                           for label in labels])
    # First maximize the number of matches, then their overlap.
    costs = np.where(overlaps > minimum, -(min(overlaps.shape) + 1. + overlaps), 0.)
    left, right = linear_sum_assignment(costs)
    return [(int(a), int(b), float(overlaps[a, b])) for a, b in zip(left, right, strict=True)
            if overlaps[a, b] > minimum]


def quad_overlap(label, proposal):
    if proposal["quad"] is None:
        return None
    first, second = (cv2.convexHull(np.asarray(item["quad"], dtype=np.float32)) for item in (label, proposal))
    area, _ = cv2.intersectConvexConvex(first, second)
    return float(area / max(1e-9, cv2.contourArea(first) + cv2.contourArea(second) - area))


def mostly_inside(box, region):
    x, y, w, h = box
    a, b, c, d = region
    area = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
    return area >= .65 * w * h and .14 * c * d <= w * h <= 1.5 * c * d


def score(photo, predictions):
    complete, partial, excluded = [normalized_labels(photo, kind) for kind in ("complete", "partial", "ignore")]
    matches = []
    used = set()
    labels = set()
    for a, b, overlap in assign(complete, predictions):
        matches.append({"id": complete[a]["id"], "box": b, "iou": overlap,
                        "quad_iou": quad_overlap(complete[a], predictions[b])})
        used.add(b)
        labels.add(a)
    leftovers = [i for i in range(len(predictions)) if i not in used]
    clipped = assign(partial, [predictions[i] for i in leftovers], minimum=.40)
    partial_boxes = {leftovers[b] for _, b, _ in clipped}
    ignored = {i for i in leftovers if i not in partial_boxes and any(
        mostly_inside(predictions[i]["bounds"], region["bounds"]) for region in excluded)}
    unmatched = [i for i in leftovers if i not in partial_boxes and i not in ignored]
    return {"complete": len(complete), "matched": len(matches), "tight_matches": sum(
                row["quad_iou"] is not None and row["quad_iou"] >= .70 for row in matches),
            "partial_regions": len(partial), "partial_matches": len(partial_boxes), "ignored": len(ignored),
            "unmatched": len(unmatched), "proposals": len(predictions),
            "matches": matches, "missed": [entry["id"] for i, entry in enumerate(complete) if i not in labels],
            "unmatched_indices": unmatched}


def photo_data(path, photo):
    with Image.open(path) as source:
        if list(source.size) != photo["size"]:
            raise ValueError(f"Unexpected image dimensions for {path.name}")
    return "data:image/jpeg;base64," + b64encode(path.read_bytes()).decode("ascii")


def run_browser(photos, folder, detector, variants, board_module):
    images = [(photo, photo_data(folder / photo["file"], photo)) for photo in photos]
    with TemporaryDirectory(dir=CACHE) as temporary, sync_playwright() as playwright:
        fixture = Path(temporary) / "detector.html"
        fixture.write_text(f'<!doctype html><base href="{(ROOT / "web").as_uri()}/">'
                           '<select id="scan-detector"><option value="standard">Standard</option>'
                           '<option value="rotated">Rotated</option></select>', encoding="utf-8")
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.route("http://**/*", lambda route: route.abort())
        page.route("https://**/*", lambda route: route.abort())
        page.set_default_timeout(12000)
        page.goto(fixture.as_uri(), wait_until="domcontentloaded")
        page.add_script_tag(path=detector.resolve())
        page.evaluate(DETECT, {"data": images[0][1], "mode": "standard"})
        arms = [("standard", "standard", None), ("rotated", "rotated", None)]
        arms.extend((path.stem, "standard", path) for path in variants)
        results = {}
        for name, mode, path in arms:
            if path is not None:
                page.add_script_tag(path=path.resolve())
                page.evaluate(DETECT, {"data": images[0][1], "mode": mode})
            rows = []
            for photo, data in images:
                result = page.evaluate(DETECT, {"data": data, "mode": mode})
                counts = score(photo, result["boxes"])
                rows.append({"file": photo["file"], "group": photo["group"], **result, **counts})
                print(f"{name} {photo['file']}: {counts['matched']}/{counts['complete']} complete "
                      f"({counts['tight_matches']} tight), {counts['partial_matches']} partial, "
                      f"{counts['unmatched']} unmatched, {result['ms']:.1f} ms", flush=True)
            results[name] = rows
        if board_module:
            page.add_script_tag(path=ROOT / "web/card-region.js")
            page.add_script_tag(path=ROOT / "web/data/board-box-verifier.js")
            page.add_script_tag(path=ROOT / "web/board-boxes.js")
            page.evaluate(DETECT, {"data": images[0][1], "mode": "rotated", "entry": "detectBoardPhotoBoxes"})
            rows = []
            for photo, data in images:
                result = page.evaluate(DETECT, {"data": data, "mode": "rotated", "entry": "detectBoardPhotoBoxes"})
                counts = score(photo, result["boxes"])
                rows.append({"file": photo["file"], "group": photo["group"], **result, **counts})
                print(f"board {photo['file']}: {counts['matched']}/{counts['complete']} complete "
                      f"({counts['tight_matches']} tight), {counts['partial_matches']} partial, "
                      f"{counts['unmatched']} unmatched, {result['ms']:.1f} ms", flush=True)
            results["board"] = rows
        browser.close()
    return results


def totals(rows):
    counts = {key: sum(row[key] for row in rows) for key in METRICS}
    return {"med_ms": round(median(row["ms"] for row in rows), 3), **counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=CACHE / "photo-geometry-gold.json")
    parser.add_argument("--detector", type=Path, default=ROOT / "web/live.js")
    parser.add_argument("--board-module", action="store_true")
    parser.add_argument("--variant", type=Path, action="append", default=[])
    parser.add_argument("--group", action="append", help="Replay only the listed photo groups.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("The output already exists")
    if not args.worker:
        command = [sys.executable, __file__, *sys.argv[1:], "--worker"]
        try:
            subprocess.run(command, cwd=ROOT, timeout=60, check=True)
        except subprocess.TimeoutExpired:
            raise SystemExit("Board photo comparison reached 60 seconds and was skipped")
        return
    manifest = json.loads(args.manifest.read_text(encoding="utf8"))
    photos = [photo for photo in manifest["photos"] if not args.group or photo["group"] in args.group]
    if not photos:
        parser.error("No photo groups selected")
    if args.group and set(args.group) != {photo["group"] for photo in photos}:
        parser.error("Unexpected photo group")
    if args.board_module and args.variant:
        parser.error("Replay the production board module independently of candidate scripts")
    rows = run_browser(photos, args.manifest.parent, args.detector, args.variant, args.board_module)
    report = {"scope": manifest["definition"],
              "labels_sha256": sha256(args.manifest.read_bytes()).hexdigest(),
              "detector_sha256": sha256(args.detector.read_bytes()).hexdigest(),
              "variant_sha256": {path.stem: sha256(path.read_bytes()).hexdigest() for path in args.variant},
              "one_to_one_box_iou_above": .50, "tight_quad_iou_at_least": .70,
              "summary": {name: totals(entries) for name, entries in rows.items()}, "arms": rows}
    if args.board_module:
        report["board_module_sha256"] = {name: sha256((ROOT / f"web/{name}").read_bytes()).hexdigest() for name in
                                         ("board-boxes.js", "data/board-box-verifier.js")}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as output:
        output.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()
