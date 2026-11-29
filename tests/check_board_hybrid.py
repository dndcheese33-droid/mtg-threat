"""Tune and replay geometry-only hybrid recovery with the original benchmark fixtures."""

import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from benchmark_board_quads import Replay, serve, sha, timing, totals
from board_quad_metrics import detection

CUTOFFS = (.55, .60, .65, .70, .74, .77, .79, .82, .86, .90, 1.1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tune", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    old = json.loads(args.previous.read_text(encoding="utf-8"))
    journal = args.out.with_suffix(".progress.jsonl")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    saved = dict(json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()) if args.resume else {}
    if not args.resume:
        journal.write_text("", encoding="utf-8")
    with serve({}) as url, sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", args=["--disable-gpu","--renderer-process-limit=1"])
        replay = Replay(browser, url, ROOT / ".cache")
        replay.page.evaluate("""() => {
          const recover = window.recoverBoardHybrid;
          window.hybridCalls = 0; window.hybridErrors = [];
            window.recoverBoardHybrid = async (...args) => {
            hybridCalls++;
            try { return await recover(...args); }
            catch (error) { hybridErrors.push(String(error)); throw error; }
          };
        }""")
        frames = []
        for name, original in old["boards"].items():
            frame = {**original["frame"], "file": Path(original["frame"]["file"])}
            if not frame["exhaustive"] or frame["split"] not in (("dev",) if args.tune else ("test","regression")):
                continue
            assert sha(frame["file"]) == frame["sha256"]
            if name in saved:
                frames.append((frame,saved[name]))
                continue
            replay.prepare(frame)
            cases = {}
            modes = ("plane","whole","large","tiles") if args.tune else ("plane","hybrid")
            for mode in modes:
                if args.tune and mode != "plane":
                    cases[mode] = replay.call("tryHybrid", mode)
                    continue
                replay.page.evaluate("""mode => {
                  document.querySelector('#plane-recovery').checked = mode === 'plane';
                  document.querySelector('#hybrid-recovery').checked = mode !== 'plane';
                }""", mode)
                cases[mode] = replay.call("baseline")
            assert replay.page.evaluate("hybridErrors") == [], replay.page.evaluate("hybridErrors")
            pure = original["arms"]["baseline"]["boxes"]
            plane = cases["plane"]["boxes"]
            assert plane[:len(pure)] == pure
            for mode in modes[1:]:
                assert cases[mode]["boxes"][:len(plane)] == plane
            frames.append((frame,cases))
            with journal.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps([name,cases])+"\n")
            print(name, {m:len(cases[m]["boxes"])-len(plane) for m in modes[1:]}, flush=True)
        assert replay.page.evaluate("hybridCalls") >= len(frames)-len(saved)
        if not args.tune:
            replay.page.close()
            preview = browser.new_page(viewport={"width":390,"height":844})
            preview.goto(url+"/index.html?boxes=hybrid")
            assert preview.locator("#hybrid-recovery").is_checked()
            assert preview.locator("#outlines-only").is_checked()
            preview.locator("#upload").set_input_files(frames[0][0]["file"])
            preview.wait_for_function("document.querySelector('#status').textContent.includes('outlines found')", timeout=30000)
        edge = browser.version
        browser.close()
    output = {"edge":edge,"boards":{}}
    for frame,cases in frames:
        output["boards"][frame["id"]] = {mode:{**result,"geometry":detection(frame,result["boxes"])}
                                          for mode,result in cases.items()}
    if args.tune:
        baseline = totals([detection(frame,cases["plane"]["boxes"]) for frame,cases in frames])
        sweep = []
        for mode in ("whole","large","tiles"):
            for cutoff in CUTOFFS:
                results = []
                for frame,cases in frames:
                    base = cases["plane"]["boxes"]
                    added = cases[mode]["boxes"][len(base):]
                    boxes = base+[box for box in added if box["score"] >= cutoff][:4]
                    results.append(detection(frame,boxes))
                sweep.append({"mode":mode,"cutoff":cutoff,**totals(results)})
        choices = [row for row in sweep if row["extras"] <= baseline["extras"] + .5*len(frames)]
        output.update(baseline=baseline,sweep=sweep,selected=max(choices,key=lambda row:
            (row["tight"],row["physical_matched"],-row["extras"])))
        print(output["selected"], flush=True)
    else:
        output["summary"] = {}
        for split in ("test","regression"):
            output["summary"][split] = {}
            for mode in ("plane","hybrid"):
                rows = [output["boards"][f["id"]][mode] for f,_ in frames if f["split"]==split]
                output["summary"][split][mode] = {**totals([row["geometry"] for row in rows]),
                    "time":timing([row["ms"] for row in rows]),"worst_extra":max(row["geometry"]["extras"] for row in rows)}
        print(json.dumps(output["summary"]), flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
