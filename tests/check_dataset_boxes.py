"""Measure the restored browser detector on annotated MTG board images."""

import argparse
import base64
import json
from pathlib import Path
import sys
from statistics import median

from playwright.sync_api import sync_playwright
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from corner_annotations import corners
from evaluate_boards import assigned, iou


def visible_boxes(annotation):
    if isinstance(annotation, str):
        annotation = json.loads(annotation)
    if len(annotation) % 4:
        raise ValueError("Incomplete groups in corner annotation")
    full = []
    partial = 0
    for offset in range(0, len(annotation), 4):
        group = annotation[offset:offset + 4]
        indices = [int(row["corner_id"] if isinstance(row, dict) else row[4]) for row in group]
        if indices != [0, 1, 2, 3]:
            raise ValueError("Unexpected corner group ordering")
        points = list(corners(group))
        count = sum(visible for _, _, visible in points)
        if not count:
            continue
        if count != 4:
            partial += 1
            continue
        x, y, _ = zip(*points)
        full.append([min(x), min(y), max(x) - min(x), max(y) - min(y)])
    return full, partial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", type=Path)
    parser.add_argument("--limit", type=int, default=24)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, help="Local detector script to replay instead of Standard.")
    parser.add_argument("--rotated", action="store_true", help="Replay the rotated contour detector.")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("The report already exists")
    if args.limit < 1:
        parser.error("Use a positive fixture limit")
    results = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.goto((ROOT / "web/index.html").as_uri())
        if args.rotated:
            page.evaluate("""() => {
              const detect = window.detectCardBoxes;
              window.detectCardBoxes = (frame, options) => detect(frame, {...options, rotated: true});
            }""")
        if args.candidate:
            page.add_script_tag(path=args.candidate.resolve())
        source = pq.ParquetFile(args.shard)
        for batch in source.iter_batches(batch_size=2, columns=["id", "image", "annotation"]):
            for row in batch.to_pylist():
                truth, partial = visible_boxes(row["annotation"])
                image = row["image"]
                if isinstance(image, dict):
                    image = image["bytes"]
                encoded = base64.b64encode(image).decode("ascii")
                detected = page.evaluate("""async encoded => {
                    const image = new Image();
                    image.src = 'data:image/jpeg;base64,' + encoded;
                    await image.decode();
                    const frame = document.createElement('canvas');
                    frame.width = image.width;
                    frame.height = image.height;
                    frame.getContext('2d').drawImage(image, 0, 0);
                    const start = performance.now();
                    return {boxes: await detectCardBoxes(frame), ms: performance.now() - start};
                }""", encoded)
                matched = len(assigned(truth, detected["boxes"], iou, .5))
                results.append({"id": row["id"], "fully_visible": len(truth), "partial": partial,
                                "proposals": len(detected["boxes"]), "matches": matched, "ms": detected["ms"]})
                if len(results) >= args.limit:
                    break
            if len(results) >= args.limit:
                break
        browser.close()
    report = {"shard": args.shard.name, "frames": len(results), "candidate": args.candidate.name if args.candidate else None,
              "median_ms": median(r["ms"] for r in results),
              **{key: sum(row[key] for row in results) for key in ("fully_visible", "partial", "proposals", "matches")},
              "fixtures": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "fixtures"}))


if __name__ == "__main__":
    main()
