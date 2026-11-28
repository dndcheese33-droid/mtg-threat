"""Replay controlled corner errors against cached print and photograph fixtures."""

import argparse
import base64
import csv
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

import cv2
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
UNIT = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
PERTURBATIONS = {
    "clean": [[0, 0]] * 4,
    "inward": [[.085, .075], [-.085, .075], [-.085, -.075], [.085, -.075]],
    "outward": [[-.095, -.08], [.095, -.08], [.095, .08], [-.095, .08]],
    "asymmetric": [[.15, -.05], [.03, .12], [-.12, -.08], [-.06, .03]],
    "offset": [[.07, -.09]] * 4,
}


def fixtures(split):
    frozen = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf-8"))
    source = [(name, ROOT / f"data/card-images/{id_}.jpg") for id_, name in frozen[split]]
    if split == "final":
        source += [("Dwarf Berserker", ROOT / ".cache/dwarf-berserker-tkhm-12.png"),
                   ("Magda, Brazen Outlaw", ROOT / ".cache/magda-actual-crop.png")]
    return [(name, path) for name, path in source if path.is_file()]


def board(name, file, seed):
    rng = np.random.default_rng(seed)
    width, height = 540, 420
    quad = np.float32([[143, 75], [318, 67], [336, 315], [162, 331]])
    quad += rng.uniform(-8, 8, quad.shape).astype(np.float32)
    background = rng.choice([[70, 118, 86], [153, 134, 104], [63, 56, 87]])
    pixels = np.clip(background + rng.normal(0, 5, (height, width, 1)), 0, 255).astype(np.uint8)
    with Image.open(file) as image:
        source = np.asarray(image.convert("RGB").resize((178, 249)))
    matrix = cv2.getPerspectiveTransform(UNIT, quad)
    transform = matrix @ np.diag([1 / 177, 1 / 248, 1])
    placed = cv2.warpPerspective(source, transform, (width, height))
    mask = cv2.fillConvexPoly(np.zeros((height, width), np.uint8), np.int32(quad), 255)
    pixels[mask > 0] = placed[mask > 0]
    pixels = cv2.GaussianBlur(pixels, (0, 0), .55)
    _, encoded = cv2.imencode(".jpg", cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 83])
    quads = {}
    for mode, offsets in PERTURBATIONS.items():
        moved = cv2.perspectiveTransform(np.float32([UNIT + offsets]), matrix)[0]
        quads[mode] = (moved / [width, height]).tolist()
    return {"name": name, "file": str(file.relative_to(ROOT)), "quads": quads,
            "image": "data:image/jpeg;base64," + base64.b64encode(encoded).decode()}


def solring_cases(folder):
    groups = defaultdict(list)
    with (folder / "corners.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            groups[row["card_id"]].append(row)
    for printing, rows in sorted(groups.items()):
        ordered = sorted(rows, key=lambda row: int(row["frame_number"]))
        row = ordered[len(ordered) // 2]
        path = folder / row["img_path"]
        quad = np.float32([[float(row[f"corner{i}_x"]), float(row[f"corner{i}_y"])] for i in range(4)])
        projection = cv2.getPerspectiveTransform(UNIT, quad)
        offsets = np.float32([UNIT + PERTURBATIONS["offset"]])
        moved = cv2.perspectiveTransform(offsets, projection)[0]
        yield {"name": "Sol Ring", "file": row["img_path"], "printing": printing,
               "quads": {"clean": quad.tolist(), "offset": moved.tolist()},
               "image": "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()}


REPLAY = """async fixtures => {
  const toFrame = async url => {
    const image = new Image();
    image.src = url;
    await image.decode();
    const frame = document.createElement('canvas');
    frame.width = image.width;
    frame.height = image.height;
    frame.getContext('2d').drawImage(image, 0, 0);
    return frame;
  };
  const warm = await toFrame(fixtures[0].image);
  await detectCardBoxes(warm);
  await matchCardArtwork(warm);
  await matchCardArtwork(warm, true);
  const rows = [];
  for (const {name, file, image, quads, printing} of fixtures) {
    const frame = await toFrame(image);
    for (const [mode, quad] of Object.entries(quads)) {
      const x = Math.min(...quad.map(point => point[0])), y = Math.min(...quad.map(point => point[1]));
      const box = [x, y, Math.max(...quad.map(point => point[0])) - x, Math.max(...quad.map(point => point[1])) - y];
      box.quad = quad;
      const start = performance.now();
      const result = await recognizeCardBox(frame, box, MTG_CARD_CATALOG, true);
      rows.push({name, file, mode, id: result.name, best: result.candidates[0]?.name || '',
        printing, bestPrint: result.candidates[0]?.printId || '',
        token: result.tokenId || '', top5: result.candidates.map(candidate => candidate.name),
        ms: +(performance.now() - start).toFixed(3)});
    }
  }
  return rows;
}"""


def replay(browser, dataset, baseline, ocr, crop_retry=False):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.route("https://**", lambda route: route.abort())
    if ocr:
        runtime = ROOT / ".cache/title-ocr-runtime"
        saved = {file.name: file for file in runtime.iterdir() if file.is_file()}

        def serve_cached(route):
            file = saved.get(route.request.url.rsplit("/", 1)[-1])
            if not file:
                route.abort()
                return
            mime = "text/javascript" if file.suffix == ".js" else "application/octet-stream"
            route.fulfill(path=file, headers={"Access-Control-Allow-Origin": "*", "Content-Type": mime})

        page.route("https://cdn.jsdelivr.net/npm/**", serve_cached)
    page.goto((ROOT / "web/index.html").as_uri())
    if baseline:
        page.evaluate(baseline.read_text(encoding="utf-8"))
    if crop_retry:
        selector = page.get_by_label("Card identification")
        assert selector.input_value() == "standard"
        selector.select_option("crop-retry")
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    if not ocr:
        page.evaluate("window.scanCardTitle = async () => []")
    result = page.evaluate(REPLAY, dataset)
    errors = page.evaluate("window.localFeatureTrialErrors || []")
    page.close()
    if errors:
        raise RuntimeError(f"Local-feature pilot failed on {len(errors)} crops: {errors[0]}")
    return result


def counts(rows):
    result = {
        "cases": len(rows),
        "identified": sum(row["id"] == row["name"] for row in rows),
        "wrong": sum(bool(row["id"]) and row["id"] != row["name"] for row in rows),
        "top1": sum(row["best"] == row["name"] for row in rows),
        "top5": sum(row["name"] in row["top5"] for row in rows),
        "median_ms": round(median(row["ms"] for row in rows), 3),
    }
    if any(row.get("printing") for row in rows):
        result["printing_top1"] = sum(row.get("printing") == row["bestPrint"] for row in rows)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "final"), required=True)
    parser.add_argument("--baseline", type=Path, help="Optional saved live.js for the before comparison.")
    parser.add_argument("--name", help="Limit the diagnostic to one card name.")
    parser.add_argument("--fixture-index", type=int, help="Replay a single fixture from the selected split.")
    parser.add_argument("--solring-dir", type=Path, help="Replay one preselected real frame per Sol Ring printing.")
    parser.add_argument("--ocr", action="store_true", help="Use the cached browser OCR runtime.")
    parser.add_argument("--crop-retry", action="store_true", help="Compare the artwork retry with the default scanner.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    seed_offset = 4210 if args.split == "dev" else 9915
    if args.solring_dir:
        dataset = list(solring_cases(args.solring_dir))
        if args.fixture_index is not None:
            dataset = dataset[args.fixture_index:args.fixture_index + 1]
    else:
        dataset = [board(name, path, seed_offset + i) for i, (name, path) in enumerate(fixtures(args.split))
                   if (args.fixture_index is None or i == args.fixture_index) and (not args.name or name == args.name)]
    if not dataset:
        parser.error("No cached fixtures match that split and name.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        runs = {"before": replay(browser, dataset, args.baseline, args.ocr)} if args.baseline or args.crop_retry else {}
        runs["current"] = replay(browser, dataset, None, args.ocr, crop_retry=args.crop_retry)
        browser.close()
    if args.crop_retry:
        assert [(row["id"], row["token"]) for row in runs["before"]] == [
            (row["id"], row["token"]) for row in runs["current"]
        ], "The artwork retry changed an automatic confirmation."
    modes = {"clean", "perturbed", "offset"} if args.solring_dir else {"clean", "perturbed", *PERTURBATIONS}
    experiment = {
        "split": args.split,
        "method": ("Real Sol Ring frames using the labeled quad and one simulated offset per printing." if args.solring_dir
                   else "Cached prints rendered on a seeded synthetic playmat, then rectified from perturbed quads."),
        "ocr": args.ocr,
        "crop_retry": args.crop_retry,
        "perturbations": PERTURBATIONS,
        "metrics": {label: {
            mode: counts([row for row in rows if row["mode"] == mode or (mode == "perturbed" and row["mode"] != "clean")])
            for mode in sorted(modes)} for label, rows in runs.items()},
        "cases": runs,
    }
    print(json.dumps(experiment["metrics"], indent=2))
    if args.output:
        args.output.write_text(json.dumps(experiment, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
