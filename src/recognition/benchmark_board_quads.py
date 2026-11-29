"""Compare frozen iTyrant board detection, plane recovery and trained quads."""

import argparse
from base64 import b64encode
from collections import Counter
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from mimetypes import guess_type
from pathlib import Path
import platform
from statistics import median
import subprocess
from threading import Thread
from time import perf_counter

import cv2
import numpy as np
from playwright.sync_api import Error, sync_playwright

from board_quad_metrics import (GROUPS, archive_boards, assigned, detection, eligible, identification,
                                pairwise, polygon)
from board_quad_recovery import from_quad, polygon_iou, recover


ROOT = Path(__file__).resolve().parents[2]
BASELINE = "e1de3de4f7149d99b48142f0f33c8362dafe3af4"
ARMS = ("baseline", "plane", "shared", "independent")
WEB_FILES = ("index.html", "live.js", "board-boxes.js", "board-guide.js", "card-region.js",
             "board-orientation.js", "scan-layout.js", "scan.js", "art.js", "data/board-box-verifier.js")
CUTS = {
    "baseline": (None,),
    "plane": (1.10, .98, .90, .84, .78, .72, .66, .61, .56, .50, .44, .36),
    "shared": (1.10, .97, .92, .87, .81, .74, .67, .60, .53, .45, .37, .29, .21, .14, .09, .045),
}
CUTS["independent"] = CUTS["shared"]
MAX_ADDITIONS = 14
PRIMARY_BUDGET = "+0.5"


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def frozen_web():
    """Check every tracked web asset against the base, then fingerprint the entry files."""
    diff = subprocess.check_output(["git", "diff", "--name-only", BASELINE, "--", "web"], cwd=ROOT)
    if diff.strip():
        raise ValueError("Replay requires the untouched web assets of the recorded baseline")
    return {name: sha(ROOT / "web" / name) for name in WEB_FILES}


@contextmanager
def serve(models):
    web = ROOT / "web"
    body = (web / "index.html").read_text(encoding="utf-8")
    end = "  })();\n  </script>"
    if body.count(end) != 1:
        raise ValueError("Could not expose the frozen photo functions in the replay page")
    expose = "    window.quadBenchmarkHooks = {detectPhoto, hasCardAspect, readBoardMatches};\n"
    page = body.replace(end, expose + end).encode("utf-8")

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def send_bytes(self, content, media):
            self.send_response(200)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path == "/index.html":
                return self.send_bytes(page, "text/html; charset=utf-8")
            if self.path.startswith("/quad-model/"):
                variant = self.path.removeprefix("/quad-model/")
                if variant in models:
                    return self.send_bytes(models[variant].read_bytes(), "application/octet-stream")
                return self.send_error(404)
            return super().do_GET()

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=web)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def photo_url(path):
    return f"data:{guess_type(path)[0] or 'image/jpeg'};base64," + b64encode(path.read_bytes()).decode("ascii")


class Replay:
    def __init__(self, browser, url, ocr_dir):
        self.page = browser.new_page(viewport={"width": 390, "height": 844})
        self.requests = Counter()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.route("https://**", lambda route: route.abort())

        def local_ocr(route):
            name = route.request.url.rsplit("/", 1)[-1]
            path = ocr_dir / name
            if not path.is_file() or name not in ("worker.min.js", "tesseract.min.js", "eng.traineddata.gz",
                    "tesseract-core-lstm.wasm.js", "tesseract-core-simd-lstm.wasm.js"):
                self.requests[f"missing {name}"] += 1
                return route.abort()
            self.requests[name] += 1
            media = "text/javascript" if name.endswith(".js") else "application/octet-stream"
            return route.fulfill(path=path, headers={"Access-Control-Allow-Origin": "*", "Content-Type": media})

        self.page.route("https://cdn.jsdelivr.net/npm/**", local_ocr)
        self.page.goto(url + "/index.html")
        self.page.add_script_tag(url=url + "/vendor/ort-1.17.3.min.js")
        self.page.add_script_tag(path=Path(__file__).with_name("board_quad_browser.js"))

    def call(self, method, argument=None, seconds=59):
        return self.page.evaluate("""async ({method, argument, seconds}) => {
          let finish;
          try {
            return await Promise.race([quadReplay[method](argument),
              new Promise((_, reject) => {finish = setTimeout(() => reject(Error('Replay timed out: ' + method)),
                seconds * 1000);})]);
          } finally {clearTimeout(finish);}
        }""", {"method": method, "argument": argument, "seconds": seconds})

    def prepare(self, board):
        if self.call("prepare", photo_url(board["file"])) != board["size"]:
            raise ValueError(f"Photo dimensions differ from the annotations for {board['id']}")

    def detectors(self, board, models):
        baseline = self.call("baseline")
        start = perf_counter()
        photo = cv2.imread(str(board["file"]), cv2.IMREAD_COLOR)
        if photo is None or list(photo.shape[1::-1]) != board["size"]:
            raise ValueError(f"OpenCV could not decode the labeled pixels of {board['id']}")
        additions, diagnosis = recover(photo, baseline["boxes"])
        plane = {"boxes": additions, "recovery": diagnosis, "recovery_ms": (perf_counter()-start)*1000}
        plane["ms"] = baseline["ms"] + plane["recovery_ms"]
        return {"baseline": baseline, "plane": plane,
                **{name: self.call("learned", name) for name in models}}


def choose_boxes(raw, arm, threshold):
    if arm == "baseline":
        return raw["baseline"]["boxes"]
    additions = [box for box in raw[arm]["boxes"] if box["score"] >= threshold]
    if arm == "plane":
        return raw["baseline"]["boxes"] + additions[:MAX_ADDITIONS]
    return additions


def totals(scores):
    keys = ("full", "full_matched", "tight", "visible", "visible_matched", "physical", "physical_matched",
            "extras", "duplicates", "ignored")
    return {key: sum(row[key] for row in scores) for key in keys}


def sweep(raws, arm):
    curve = []
    for cut in CUTS[arm]:
        metrics = [(board["id"], detection(board, choose_boxes(raw, arm, cut))) for board, raw in raws]
        rows = [value for _, value in metrics]
        numbers = totals(rows)
        worst = max(metrics, key=lambda pair: pair[1]["extras"])
        worst_duplicate = max(metrics, key=lambda pair: pair[1]["duplicates"])
        curve.append({"cutoff": cut, **numbers, "extra_per_board": numbers["extras"] / len(rows),
                      "duplicate_per_board": numbers["duplicates"] / len(rows),
                      "most_extra": {"board": worst[0], "count": worst[1]["extras"]},
                      "most_duplicate": {"board": worst_duplicate[0], "count": worst_duplicate[1]["duplicates"]}})
    return curve


def calibrate(dev, arms):
    curves = {arm: sweep(dev, arm) for arm in arms}
    baseline = curves["baseline"][0]["extra_per_board"]
    operating_points = {}
    for margin in (.5, 2.):
        limit = baseline + margin
        for arm in arms:
            rows = [row for row in curves[arm] if row["extra_per_board"] <= limit]
            chosen = max(rows, key=lambda row: (row["physical_matched"], row["tight"], -row["extras"]))
            operating_points.setdefault(arm, {})[f"+{margin:g}"] = chosen
    return {"baseline_extra_per_board": baseline, "operating_points": operating_points, "curves": curves}


def read_arm(replay, board, raw, arm, cut, previous=None):
    predictions = choose_boxes(raw, arm, cut)
    baseline_count = len(raw["baseline"]["boxes"]) if arm in ("baseline", "plane") else 0
    reuse = previous and "recognition" in previous and previous["boxes"] == predictions
    try:
        reads = previous["recognition"] if reuse else replay.call(
            "read", {"predictions": predictions, "baselineCount": baseline_count})
    except Error as error:
        if "timed out" not in str(error) and "time limit" not in str(error):
            raise
        return {"error": str(error), "detector_ms": raw[arm]["ms"], "boxes": predictions}
    identity = identification(board, reads)
    return {"boxes": predictions, "detector_ms": raw[arm]["ms"], "reader_ms": reads["ms"],
            "e2e_ms": reads["ms"] + raw[arm]["ms"], "recognition": reads, "identity": identity,
            "reader_reused": bool(reuse)}


def planted(replay, board, baseline_read):
    corrections = [item for item in board.get("identity_labels", []) if item.get("hand_corrected") and eligible(item)]
    if not corrections:
        return None
    truth = {**board, "identity_labels": corrections}
    if "error" in baseline_read:
        return {"labels": len(corrections), "error": baseline_read["error"]}
    # Hold the rest of the board context steady. Replace matching detector boxes
    # and insert a corrected box only when the detector missed that card.
    predictions = baseline_read["boxes"].copy()
    original_indices = list(range(len(predictions)))
    full, visible = pairwise(corrections, predictions, board["size"])
    match = {i: j for i, j, _ in assigned(np.maximum(full, visible), .35)}
    for i, item in enumerate(corrections):
        proposal = from_quad(item["quad"], np.array(board["size"]), partial=item.get("partial"))
        if i in match:
            predictions[match[i]] = proposal
            original_indices[match[i]] = -1
        else:
            predictions.append(proposal)
            original_indices.append(-1)
    corrected = replay.call("read", {"predictions": predictions, "originalIndices": original_indices})
    baseline = identification(truth, baseline_read["recognition"])
    result = identification(truth, corrected)
    # Compare only cases that had a region to start with to separate the crop
    # geometry effect from the effect of inserting a missed detection.
    detected = {**truth, "identity_labels": [item for i, item in enumerate(corrections) if i in match]}
    return {"labels": len(corrections), "baseline": baseline, "corrected": result, "crops": corrected,
            "same_detected_subset": {"labels": len(match), "baseline": identification(detected, baseline_read["recognition"]),
                                     "corrected": identification(detected, corrected)}}


def clarification(replay, pair, overview, closeup, arms):
    close_board, wide_board = pair["closeup"], pair["overview"]
    newly_visible = {row["id"]: row for row in close_board["labels"] if row["visibility"] >= .65 and
                     any(old["id"] == row["id"] and old["visibility"] == 0 for old in wide_board["labels"])}
    wide = {row["id"]: row for row in wide_board["labels"]}
    output = {}
    regions = [region for arm in arms for region in closeup[arm].get("recognition", {}).get("regions", [])]
    alignment = replay.call("register", {"overview": photo_url(wide_board["file"]), "regions": regions})
    offset = 0
    for arm in arms:
        if "identity" not in closeup[arm] or "identity" not in overview[arm]:
            output[arm] = {"error": "A reader call did not complete"}
            offset += len(closeup[arm].get("recognition", {}).get("regions", []))
            continue
        after = closeup[arm]["identity"]
        before = {row["label"]: row for row in overview[arm]["identity"]["matches"]}
        detections = []
        for match in after["matches"]:
            label = match["label"]
            previous = before.get(label, {})
            hidden = label in newly_visible
            if not hidden and not eligible(wide[label]):
                continue
            if not hidden and previous.get("displayed") == match["expected"]:
                continue
            mapped = alignment["mapped"][offset + match["region"]] if alignment["ok"] else None
            iou = polygon_iou(wide[label]["quad"], polygon(mapped, wide_board["size"])) if mapped else None
            detections.append({"id": label, "expected": match["expected"], "confirmed": match["confirmed"],
                               "displayed": match["displayed"], "was_fully_hidden": hidden, "mapped": mapped,
                               "mapping_iou": iou, "correctly_placed": iou is not None and iou >= .30})
        offset += len(closeup[arm]["recognition"]["regions"])
        output[arm] = {"cards": detections, "correct_mapped": sum(
            row["correctly_placed"] and row["expected"] == row["displayed"] for row in detections),
            "hidden_correct_mapped": sum(row["was_fully_hidden"] and row["correctly_placed"] and
                                         row["expected"] == row["displayed"] for row in detections)}
    coverage = alignment["coverage"]
    return {"session": pair["session"], "overview": wide_board["id"], "closeup": close_board["id"],
            "hidden_in_first": [{key: row[key] for key in ("id", "name")} for row in newly_visible.values()],
            "registration": alignment["ok"], "coverage": coverage,
            "guide_area_gate": bool(coverage and coverage[2] * coverage[3] <= .65), "arms": output}


def timing(values):
    return {"n": len(values), "median_ms": median(values), "p95_ms": float(np.percentile(values, 95))} if values else None


def summarize(raws, arms, calibration, replay_rows):
    result = {}
    for arm in arms:
        cut = calibration["operating_points"][arm][PRIMARY_BUDGET]["cutoff"]
        scores = [detection(board, choose_boxes(raw, arm, cut)) for board, raw in raws if board["exhaustive"]]
        reports = [replay_rows[board["id"]][arm] for board, _ in raws if board["id"] in replay_rows]
        reads = [report for report in reports if "identity" in report]
        subgroups = {}
        for group in GROUPS:
            numbers = dict(sum_group(scores, group), **{
                f"reader_{key}": value for key, value in sum_group([item["identity"] for item in reads], group).items()})
            subgroups[group] = numbers
        name_keys = ("labels", "confirmed_correct", "displayed_correct", "confirmed_wrong", "displayed_wrong", "raw_top_correct")
        quantities = ("summary_copies", "quantity_confirmed_correct", "quantity_displayed_correct")
        counts = {key: sum(item["identity"][key] or 0 for item in reads if item["identity"]["summary_available"])
                  for key in quantities}
        counts.update({key: sum(item["identity"][key] or 0 for item in reads) for key in (
            "extra_displayed_quantity", "extra_confirmed_quantity", "exact_displayed_multiset", "exact_confirmed_multiset")})
        result[arm] = {"cutoff": cut, "geometry": totals(scores), "groups": subgroups,
                       "detector": timing([raw[arm]["ms"] for _, raw in raws]),
                       "reader": timing([item["reader_ms"] for item in reads]),
                       "end_to_end": timing([item["e2e_ms"] for item in reads]),
                       "identity": {key: sum(item["identity"][key] for item in reads) for key in name_keys},
                       "counts": counts, "reader_errors": sum("error" in item for item in reports)}
    return result


def sum_group(entries, group):
    values = Counter()
    for entry in entries:
        values.update(entry["groups"][group])
    return dict(values)


def load_fixture_manifest(path):
    value = json.loads(path.read_text(encoding="utf-8"))

    def row(board):
        file = path.parent / board["file"]
        if sha(file) != board["sha256"]:
            raise ValueError(f"Frozen fixture changed: {file.name}")
        return {**board, "file": file, "exhaustive": True}

    boards = [row(board) for board in value["boards"]]
    dev = {board["session"] for board in boards if board["split"] == "dev"}
    test = {board["session"] for board in boards if board["split"] == "test"}
    if dev & test:
        raise ValueError("A board session appears in both development and test")
    return boards, [
        {"session": pair["session"], "overview": row(pair["overview"]), "closeup": row(pair["closeup"])}
        for pair in value["pairs"]], value["art"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True, help="Parent of the shared/ and independent/ training output")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--geometry-only", action="store_true")
    parser.add_argument("--development-only", action="store_true", help="Calibrate without playing the frozen test")
    parser.add_argument("--reuse-reads", type=Path, help="Reuse same-crop reads from a previous replay on this device")
    parser.add_argument("--smoke", action="store_true", help="Use three development fixtures only")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    source = args.source.resolve()
    web = frozen_web()
    fixtures, pairs, artwork = load_fixture_manifest(args.fixtures.resolve())
    models = {name: args.models.resolve() / name / "board-quads.onnx" for name in ("shared", "independent")}
    metadata = {name: json.loads(model.with_name("training.json").read_text(encoding="utf-8")) for name, model in models.items()}
    for name, model in models.items():
        trained_art = json.loads(model.with_name("artwork.json").read_text(encoding="utf-8"))
        if trained_art != artwork:
            raise ValueError(f"{name} model and fixture artwork manifests differ")
        metadata[name]["sha256"] = sha(model)
    ocr = source / ".cache/title-ocr-runtime"
    if not args.geometry_only and not (ocr / "eng.traineddata.gz").is_file():
        parser.error(f"Existing offline Tesseract assets are required at {ocr}")
    ocr_hashes = {item.name: sha(item) for item in sorted(ocr.glob("*")) if item.is_file()}
    fixture_hash = sha(args.fixtures)
    previous_boards = {}
    previous = json.loads(args.reuse_reads.read_text(encoding="utf-8")) if args.reuse_reads else None
    if previous:
        if previous["sources"] != web or previous["fixture_hash"] != fixture_hash or any(
                previous["models"][name]["sha256"] != metadata[name]["sha256"] for name in models):
            parser.error("The prior replay used different browser assets, fixtures or model weights")
        if previous["runtime"].get("ocr_asset_sha256", ocr_hashes) != ocr_hashes:
            parser.error("The prior replay used different OCR assets")
        previous_boards = previous["boards"]
    dev = [board for board in fixtures if board["split"] == "dev"]
    final = [board for board in fixtures if board["split"] == "test"]
    archived = archive_boards(source)
    if args.development_only:
        final, archived, pairs = [], [], []
    if args.smoke:
        dev, final, archived, pairs = dev[:3], [], [], []
    readings, raw_rows, paired, controls = {}, {}, [], {}
    by_split = {"dev": [], "test": [], "regression": [], "paired": []}
    args.out.parent.mkdir(parents=True, exist_ok=True)

    with serve(models) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", args=["--disable-gpu"])
        replay = Replay(browser, url, ocr)
        version = browser.version
        if previous and (previous["runtime"]["edge"], previous["runtime"]["processor"]) != (version, platform.processor()):
            parser.error("The prior replay used a different browser version or processor")
        replay.prepare(dev[0])
        cold = {"baseline": replay.call("baseline")["ms"]}
        for name in models:
            cold[name] = replay.call("loadModel", {"variant": name, "meta": metadata[name]})
            replay.call("learned", name)
        for board in dev:
            replay.prepare(board)
            by_split["dev"].append((board, replay.detectors(board, models)))
        calibration = calibrate(by_split["dev"], ARMS)
        cuts = {arm: calibration["operating_points"][arm][PRIMARY_BUDGET]["cutoff"] for arm in ARMS}
        print("Development cuts", cuts, flush=True)
        if args.smoke and not args.geometry_only:
            board, raw = by_split["dev"][-1]
            readings[board["id"]] = {arm: read_arm(replay, board, raw, arm, cuts[arm]) for arm in ARMS}
        elif not args.development_only and not args.geometry_only:
            replay.prepare(dev[0])
            warm = replay.call("baseline")
            reading = replay.call("read", {"predictions": warm["boxes"], "baselineCount": len(warm["boxes"])})
            cold["first_reader_photo"] = reading["ms"]

        def replay_board(board, index):
            replay.prepare(board)
            raw = replay.detectors(board, models)
            by_split[board["split"]].append((board, raw))
            if args.geometry_only:
                return {}
            chosen = {}
            prior = previous_boards.get(board["id"], {})
            old = prior.get("arms", {}) if prior.get("frame", {}).get("sha256") == sha(board["file"]) else {}
            arms = ARMS[index % len(ARMS):] + ARMS[:index % len(ARMS)]
            for arm in arms:
                chosen[arm] = read_arm(replay, board, raw, arm, cuts[arm], old.get(arm))
            readings[board["id"]] = chosen
            return chosen

        for index, board in enumerate([*final, *archived]):
            result = replay_board(board, index)
            if not args.geometry_only and any(item.get("hand_corrected") for item in board.get("identity_labels", [])):
                controls[board["id"]] = planted(replay, board, result["baseline"])
            print(f"{board['split']} {board['id']}: " + ", ".join(
                f"{arm} {result[arm].get('reader_ms', 0):.0f} ms reader" for arm in ARMS if arm in result), flush=True)
        if not args.geometry_only:
            for pair in pairs:
                overview = replay_board(pair["overview"], 0)
                closeup = replay_board(pair["closeup"], 1)
                paired.append(clarification(replay, pair, overview, closeup, ARMS))
                print(f"Pair {pair['session']}: registration {paired[-1]['registration']}", flush=True)
        requests, errors = replay.requests, replay.errors
        browser.close()

    summary = {split: summarize(rows, ARMS, calibration, readings) for split, rows in by_split.items() if rows}
    for split, raws in by_split.items():
        for board, raw in raws:
            row = raw_rows[board["id"]] = {
                "frame": {**board, "file": str(board["file"]), "sha256": sha(board["file"])},
                "recovery": raw["plane"]["recovery"], "recovery_ms": raw["plane"]["recovery_ms"], "arms": {}}
            for arm in ARMS:
                predictions = choose_boxes(raw, arm, cuts[arm])
                row["arms"][arm] = {"boxes": predictions, "detector_ms": raw[arm]["ms"],
                                    "geometry": detection(board, predictions), **readings.get(board["id"], {}).get(arm, {})}
    curves = {split: {arm: sweep(filtered, arm) for arm in ARMS} for split, raws in by_split.items()
              if split in ("test", "regression") and (filtered := [(board, raw) for board, raw in raws if board["exhaustive"]])}
    report = {"baseline_commit": BASELINE, "sources": web, "models": metadata, "fixture_hash": fixture_hash,
              "scope": "Desktop Edge on Windows, OCR fetched from local cache. All real boards are regression.",
              "runtime": {"platform": platform.platform(), "processor": platform.processor(), "edge": version,
                          "opencv": cv2.__version__, "ort_web": "1.17.3", "ocr_fetches": requests,
                          "ocr_asset_sha256": ocr_hashes, "page_errors": errors},
              "cold_ms": cold, "development": calibration, "summary": summary, "curves": curves,
              "boards": raw_rows, "hand_corrected": controls, "clarification": paired}
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}", flush=True)


if __name__ == "__main__":
    main()
