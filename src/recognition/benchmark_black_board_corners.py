"""Replay black-border corner detection on artwork-separated synthetic boards."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import cv2
from playwright.sync_api import sync_playwright

from benchmark_board_quads import photo_url, serve, sha, timing
from board_corner_metrics import aggregate, score_frame
from board_quad_metrics import archive_boards, detection
from board_quad_scenes import PROFILES, SPLIT_SEEDS, render
from prepare_corner_artwork import training_manifest


MODES = ("sleeve-edges", "edge-widest", "edge-overlap")
CUTS = (.04, .10, .15, .20, .25, .30, .35, .40, .45, .50, .55, .60, .65, .70, .75, .80, .85, .90, .95, 1.01)
COUNTS = {"dev": (14, 4, 2), "test": (28, 7, 4)}
KINDS = ("all_black", "mixed", "nonblack_control")
EXTRAS_PER_BOARD = 1.0
NONBLACK_EXTRA_PER_CONTROL = .5
PHONE_CONTROLS = {"tiles": .55, "plane-assisted": .40, "edge-tiles": .60, "sleeve-edges": .60,
                  "edge-recovery": .60, "edge-widest": .60, "edge-tile": .60, "edge-overlap": .65}
BLACK_BOARD_MODES = {"edge-tiles", "sleeve-edges", "edge-recovery", "edge-widest", "edge-tile", "edge-overlap"}
RUN = """async ({data, mode}) => {
  const image = new Image();
  image.src = data;
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  canvas.getContext("2d").drawImage(image, 0, 0);
  try {
    const boxes = await window.blackBoardDetect(canvas, {mode, cutoff: 0.04, limit: 64});
    return boxes;
  } finally { canvas.width = canvas.height = 0; }
}"""


def build_fixtures(artwork, directory, seed_offset=0):
    """Use unseen boards and disjoint artwork, plus separate border controls."""
    sets = training_manifest(artwork, "mixed")
    directory.mkdir(parents=True, exist_ok=True)
    reports = []
    for split, counts in COUNTS.items():
        prints = sets[split]
        for kind, count in zip(KINDS, counts, strict=True):
            candidates = [card for card in prints if (
                kind == "mixed" or (card.border == "black") == (kind == "all_black"))]
            if not candidates:
                raise ValueError(f"The {split} artwork lacks prints required for {kind}")
            for i in range(count):
                name = f"{split}-{kind}-{i+1:02d}"
                profile = PROFILES[i % len(PROFILES)]
                start = SPLIT_SEEDS[split] + 10_000 + KINDS.index(kind)*100 + seed_offset
                for offset in range(16):
                    seed = start + i + offset*1000
                    size = (1200, 900) if i % 3 else (900, 1200)
                    image, labels = render(candidates, seed, profile, size, export=True)
                    if kind != "mixed" or len({label["border"] for label in labels}) > 1:
                        break
                else:
                    raise ValueError(f"The {split} artwork could not produce a mixed-border fixture")
                file = directory / f"{name}.jpg"
                if not cv2.imwrite(str(file), image, [cv2.IMWRITE_JPEG_QUALITY, 96]):
                    raise OSError(f"Could not write {file}")
                reports.append({
                    "id": name, "split": split, "category": kind, "profile": profile, "seed": seed,
                    "file": file.name, "size": list(size), "sha256": sha(file), "labels": labels,
                })
    manifest = directory / "fixtures.json"
    manifest.write_text(json.dumps({"artwork_sha256": sha(artwork), "seed_offset":seed_offset, "frames": reports}, indent=2)+"\n",
                        encoding="utf-8")
    return reports


def scored(frame, boxes):
    black = {**frame, "labels": [{**label, "evaluation": label["border"] == "black"}
                                  for label in frame["labels"]]}
    report = score_frame(black, boxes)
    used = {label["box"] for label in report["labels"] if label["box"] is not None}
    extras = [box for i, box in enumerate(boxes) if i not in used]
    other = {**frame, "labels": [{**label, "evaluation": label["border"] != "black"}
                                  for label in frame["labels"]]}
    ignored_border = score_frame(other, extras)
    return {"corner_rows": report["labels"], "extras": len(extras),
            "nonblack_hits": sum(row["box"] is not None for row in ignored_border["labels"]),
            "nonblack_cards": len(ignored_border["labels"])}


def summarized(rows):
    extras = [row["extras"] for row in rows]
    return {**aggregate([label for row in rows for label in row["corner_rows"]]),
            "boards": len(rows), "extras": sum(extras), "worst_extras": max(extras, default=0),
            "nonblack_hits": sum(row["nonblack_hits"] for row in rows),
            "nonblack_cards": sum(row["nonblack_cards"] for row in rows)}


def measure(frames, raw, mode, cutoff):
    rows = []
    for frame in frames:
        replay = raw[mode, frame["id"]]
        boxes = [box for box in replay["boxes"] if box["score"] >= cutoff]
        rows.append({"frame": frame["id"], "category": frame["category"], "boxes": boxes,
                     **scored(frame, boxes), "wall_ms": replay["wall_ms"]})
    return {kind: {**summarized([row for row in rows if row["category"] == kind]),
                   "timing": timing([row["wall_ms"] for row in rows if row["category"] == kind])}
            for kind in KINDS}, rows


def region_metrics(frames, raw, mode, cutoff, *, black_only=False):
    keys = ("full", "full_matched", "visible", "visible_matched", "physical", "physical_matched", "extras", "duplicates")
    totals = dict.fromkeys(keys, 0)
    worst = 0
    for frame in frames:
        boxes = [box for box in raw[mode, frame["id"]]["boxes"] if box["score"] >= cutoff]
        board = {**frame, "ignore": frame.get("ignore", [])}
        if black_only:
            board["labels"] = [label for label in frame["labels"] if label["border"] == "black"]
        result = detection(board, boxes)
        worst = max(worst, result["extras"])
        for key in keys:
            totals[key] += result[key]
    return {**totals, "worst_extras": worst, "boards": len(frames)}


def calibrate(frames, raw, mode):
    best = None
    trials = []
    for cutoff in CUTS:
        summary, _ = measure(frames, raw, mode, cutoff)
        positive, mixed, negative = (summary[kind] for kind in KINDS)
        all_count = sum(category["boards"] for category in summary.values())
        extras = sum(category["extras"] for category in summary.values())
        trials.append({"cutoff": cutoff, "summary": summary})
        if mode in BLACK_BOARD_MODES:
            # This comparison is explicitly for a known all-black board.
            allowed = positive["extras"] <= .5 * positive["boards"]
        else:
            allowed = extras <= EXTRAS_PER_BOARD * all_count and negative["extras"] <= NONBLACK_EXTRA_PER_CONTROL * negative["boards"]
        if not allowed:
            continue
        strict = positive["all"]["passes"]["0.1"]
        covered = positive["occluded"]["passes"]["0.1"]
        close = positive["all"]["passes"]["0.2"]
        rank = (strict, covered, close, mixed["all"]["passes"]["0.1"], -extras, cutoff)
        if best is None or rank > best[0]:
            best = (rank, cutoff, summary)
    return {"cutoff": best[1], "summary": best[2], "trials": trials}


def check_preview(browser, url, file, modes):
    page = browser.new_page(viewport={"width": 390, "height": 844},
                            is_mobile=True, has_touch=True)
    model_requests = []
    page.on("request", lambda request: model_requests.append(request.url) if request.url.endswith(".onnx") else None)
    try:
        page.goto(url+"/black-corners.html")
        picker = page.locator("#detector-mode")
        offered = set(picker.locator("option").evaluate_all("options => options.map(option => option.value)"))
        modes = [mode for mode in modes if mode in offered]
        if not modes:
            return {}
        picker.select_option(modes[0])
        page.locator("#photo-file").set_input_files(file)
        checked = {}
        for mode in modes:
            picker.select_option(mode)
            page.wait_for_function("""() => {
              const text = document.querySelector('#status').textContent;
              return text.includes('outlined') || text.startsWith('No black-bordered') ||
                text.startsWith('No card outlines') || text.startsWith('No card candidates');
            }""", timeout=30000)
            checked[mode] = page.locator("#status").inner_text()
        if set(modes) <= {"edge-tiles", "sleeve-edges", "edge-recovery", "edge-widest"}:
            assert not model_requests
        canvas = page.locator("#board-view")
        assert canvas.is_visible()
        assert canvas.evaluate("node => node.width > 1 && node.height > 1")
        page.locator("#show-corners").uncheck()
        assert canvas.get_attribute("aria-label") == "Board photo"
        return checked
    finally:
        page.close()


def replay_modes(frames, directory, modes, journal, resume):
    raw = {}
    if resume and journal.exists():
        for line in journal.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            raw[entry["mode"], entry["frame"]] = entry
    with serve({}) as url, sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", args=["--disable-gpu", "--renderer-process-limit=1"])
        try:
            with journal.open("a" if resume else "w", encoding="utf-8") as progress:
                for mode in modes:
                    work = [frame for frame in frames if (mode, frame["id"]) not in raw]
                    if not work:
                        continue
                    page = browser.new_page(viewport={"width": 390, "height": 844})
                    try:
                        page.goto(url+"/black-corners.html")
                        page.wait_for_function("typeof window.blackBoardDetect === 'function'")
                        page.evaluate(RUN, {"data": photo_url(directory / work[0]["file"]), "mode": mode})
                        for frame in work:
                            payload = {"data": photo_url(directory / frame["file"]), "mode": mode}
                            start = perf_counter()
                            boxes = page.evaluate(RUN, payload)
                            elapsed = (perf_counter()-start)*1000
                            row = {"mode": mode, "frame": frame["id"], "boxes": boxes, "wall_ms": elapsed}
                            raw[mode, frame["id"]] = row
                            progress.write(json.dumps(row)+"\n")
                            progress.flush()
                        print(f"{mode}: captured {len(work)} frames", flush=True)
                    finally:
                        page.close()
            fixture = next(frame for frame in frames if frame["category"] == "all_black")
            preview = check_preview(browser, url, directory / fixture["file"], modes)
            if preview:
                print("Phone-sized upload and mode switching verified", flush=True)
            return raw, browser.version, preview
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artwork", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--archive-root", type=Path, help="Project root with local labeled photos to replay")
    parser.add_argument("--modes", nargs="+", default=MODES)
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--seed-offset", type=int, default=0)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    output = args.out.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    directory = args.fixtures or output.parent / "black-fixtures"
    manifest = directory / "fixtures.json"
    if manifest.exists():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if sha(args.artwork) != data["artwork_sha256"] or args.seed_offset != data.get("seed_offset",0):
            raise ValueError("Artwork manifest or seed offset differs. Select a new --fixtures location.")
        frames = data["frames"]
        for frame in frames:
            if sha(directory / frame["file"]) != frame["sha256"]:
                raise ValueError(f"Fixture changed: {frame['id']}")
    else:
        frames = build_fixtures(args.artwork, directory, args.seed_offset)
    if args.generate_only:
        print(f"Wrote {len(frames)} fixtures to {directory}", flush=True)
        return
    journal = output.with_suffix(".progress.jsonl")
    archives = []
    if args.archive_root:
        archives = [photo for photo in archive_boards(args.archive_root.resolve())
                    if photo["labels"] and photo["file"].is_file()]
    raw, edge, preview = replay_modes([*frames, *archives], directory, args.modes, journal, args.resume)
    dev = [frame for frame in frames if frame["split"] == "dev"]
    test = [frame for frame in frames if frame["split"] == "test"]
    report = {"edge": edge, "preview": preview, "fixtures_sha256": sha(manifest), "budget": {"extras_per_board": EXTRAS_PER_BOARD,
              "extras_per_nonblack_control": NONBLACK_EXTRA_PER_CONTROL, "edge_tiles_extras_per_all_black_board": .5}, "modes": {}}
    for mode in args.modes:
        choice = calibrate(dev, raw, mode)
        cutoff = PHONE_CONTROLS.get(mode,choice["cutoff"])
        summary, boards = measure(test, raw, mode, cutoff)
        all_black = [frame for frame in test if frame["category"] == "all_black"]
        report["modes"][mode] = {
            "calibration": choice, "phone_cutoff": cutoff, "test": summary, "test_boards": boards,
            "test_all_black_regions": region_metrics(all_black, raw, mode, cutoff, black_only=True),
            "test_all_black_curve": {str(cut): measure(all_black, raw, mode, cut)[0]["all_black"]
                                     for cut in CUTS},
        }
        if archives:
            report["modes"][mode]["archives"] = {str(cut): region_metrics(archives, raw, mode, cut)
                                                   for cut in sorted({.04, .50, .55, .60, .65, cutoff})}
        compact = {kind: {key: metric[key] for key in ("all", "occluded", "extras", "nonblack_hits")}
                   for kind, metric in summary.items()}
        print(mode, cutoff, json.dumps(compact), flush=True)
    output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
