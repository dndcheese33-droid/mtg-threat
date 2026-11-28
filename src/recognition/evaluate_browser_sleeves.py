"""Measure browser box detection on paired synthetic boards with light and dark sleeves."""

import argparse
import base64
from collections import defaultdict
import json
from pathlib import Path
import statistics

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

from evaluate_boards import ROOT, assigned, iou


FRAME_WIDTH, FRAME_HEIGHT = 900, 520
SLEEVE_COLORS = {"light": (216, 218, 220), "dark": (28, 28, 29)}


def scene(prints, width, seed, sleeve_color):
    rng = np.random.default_rng(seed)
    mat = np.array((33, 36, 39) if seed % 2 else (36, 28, 74))
    noise = rng.normal(0, 4, (FRAME_HEIGHT, FRAME_WIDTH, 1))
    image = np.clip(mat + noise, 0, 255).astype(np.uint8)
    height = width * 1.40
    spacing = width * (0.95 if seed % 2 else 1.25)
    boxes = []
    for position, (printing, _) in enumerate(prints):
        card = cv2.imread(str(ROOT / "data/card-images" / f"{printing}.jpg"))
        if card is None:
            raise OSError(f"Missing local printing {printing}")
        sleeve = np.full((280, 200, 3), sleeve_color, dtype=np.uint8)
        sleeve[8:-8, 6:-6] = cv2.resize(card, (188, 264), interpolation=cv2.INTER_AREA)
        cv2.rectangle(sleeve, (1, 1), (198, 278), tuple(min(255, n + 7) for n in sleeve_color), 2)

        center = np.array([FRAME_WIDTH / 2 + (position - 1) * spacing,
                           FRAME_HEIGHT / 2 + rng.uniform(-45, 45)])
        radians = rng.uniform(-0.27, 0.27)
        cos, sin = np.cos(radians), np.sin(radians)
        unit = np.array([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]])
        corners = (unit * (width, height)) @ np.array([[cos, sin], [-sin, cos]])
        corners = (corners + center + rng.uniform(-0.045, 0.045, (4, 2)) * width).astype(np.float32)
        transform = cv2.getPerspectiveTransform(np.float32([[0, 0], [199, 0], [199, 279], [0, 279]]), corners)
        surface = cv2.warpPerspective(sleeve, transform, (FRAME_WIDTH, FRAME_HEIGHT))
        mask = cv2.warpPerspective(np.full((280, 200), 255, np.uint8), transform,
                                   (FRAME_WIDTH, FRAME_HEIGHT), flags=cv2.INTER_NEAREST)
        image[mask > 0] = surface[mask > 0]
        x, y, w, h = cv2.boundingRect(corners)
        boxes.append((x / FRAME_WIDTH, y / FRAME_HEIGHT, w / FRAME_WIDTH, h / FRAME_HEIGHT))

    glow = np.zeros((FRAME_HEIGHT, FRAME_WIDTH), np.float32)
    cv2.ellipse(glow, (FRAME_WIDTH // 2, FRAME_HEIGHT // 2 - 30),
                (round(width * .22), round(width * .08)), 22, 0, 360, .45, -1)
    glow = cv2.GaussianBlur(glow, (0, 0), width * .06)[..., None]
    gradient = np.linspace(.83, 1.08, FRAME_HEIGHT)[:, None, None]
    image = np.clip(image * gradient * (1 - glow) + 255 * glow, 0, 255).astype(np.uint8)
    image = cv2.GaussianBlur(image, (3, 3), .55)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 81])
    if not ok:
        raise ValueError("Could not encode the synthetic board")
    return "data:image/jpeg;base64," + base64.b64encode(encoded).decode(), boxes


def test_cases(prints):
    for offset in range(0, len(prints), 3):
        cards = prints[offset:offset + 3]
        for width in (90, 145, 190):
            seed = 21179 + offset + 10 * width
            for label, color in SLEEVE_COLORS.items():
                source, boxes = scene(cards, width, seed, color)
                yield {"seed": seed, "width_px": width, "sleeve": label, "source": source,
                       "truth": boxes, "printings": [printing for printing, _ in cards]}


def evaluate(browser, cases, baseline):
    page = browser.new_page()
    page.goto((ROOT / "web/index.html").as_uri())
    if baseline:
        page.add_script_tag(path=baseline)
    measurements = []
    for case in cases:
        found = page.evaluate("""async source => {
          const image = new Image();
          image.src = source;
          await image.decode();
          const canvas = document.createElement('canvas');
          canvas.width = image.width;
          canvas.height = image.height;
          canvas.getContext('2d').drawImage(image, 0, 0);
          const start = performance.now();
          const boxes = await window.detectCardBoxes(canvas);
          return {boxes, latency_ms: performance.now() - start};
        }""", case["source"])
        matches = assigned(case["truth"], found["boxes"], iou, .50)
        measurements.append({key: value for key, value in case.items() if key != "source"} |
                            found | {"matched": len(matches)})
    page.close()
    return measurements


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["sleeve"]].append(row)
    return {sleeve: {"boards": len(items), "cards": sum(len(row["truth"]) for row in items),
                     "matched": sum(row["matched"] for row in items),
                     "proposals": sum(len(row["boxes"]) for row in items),
                     "median_ms": round(statistics.median(row["latency_ms"] for row in items), 1)}
            for sleeve, items in groups.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "final"), default="final")
    parser.add_argument("--baseline", type=Path, help="An alternate baseline live.js. Defaults to the current site.")
    parser.add_argument("--candidate", type=Path, help="A frozen detector implementation to compare against.")
    parser.add_argument("--output", type=Path, default=ROOT / "results/browser_sleeve_comparison.json")
    args = parser.parse_args()
    prints = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf-8"))[args.split]
    cases = list(test_cases(prints))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        reports = {"baseline": evaluate(browser, cases, args.baseline)}
        if args.candidate:
            reports["candidate"] = evaluate(browser, cases, args.candidate)
        browser.close()
    summary = {version: summarize(rows) for version, rows in reports.items()}
    args.output.write_text(json.dumps({"split": args.split, "iou": .50, "summary": summary,
                                      "per_board": reports, "candidate_source": str(args.candidate) if args.candidate else None},
                                     indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
