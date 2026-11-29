"""Replay the browser plane option and verify its effect on the production photo path."""

import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from benchmark_board_quads import Replay, serve, sha, timing, totals
from board_quad_metrics import detection


def control(page):
    result = page.evaluate("""async () => {
      const frame = document.createElement('canvas');
      frame.width = 680; frame.height = 500;
      const ctx = frame.getContext('2d');
      ctx.fillStyle = '#777'; ctx.fillRect(0,0,680,500);
      const shapes = [[110,112,.34],[305,105,1.66],[520,285,-1.11],[279,353,.63]];
      const boxes = shapes.map(([x,y,angle]) => {
        ctx.save(); ctx.translate(x,y); ctx.rotate(angle); ctx.fillStyle = '#e1e1e1';
        ctx.fillRect(-34,-47.5,68,95); ctx.restore();
        const quad = [[-34,-47.5],[34,-47.5],[34,47.5],[-34,47.5]].map(([u,v]) =>
          [(x+u*Math.cos(angle)-v*Math.sin(angle))/680,(y+u*Math.sin(angle)+v*Math.cos(angle))/500]);
        const xs = quad.map(p=>p[0]), ys = quad.map(p=>p[1]);
        return Object.assign([Math.min(...xs),Math.min(...ys),Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys)], {quad});
      });
      const {cv} = await cardVision();
      const tooFew = boxes.slice(0,2), anchors = boxes.slice(0,3);
      if (recoverBoardPlane(cv,frame,tooFew,()=>true) !== tooFew) throw Error('Expected exact fallback');
      if (recoverBoardPlane(cv,frame,anchors,()=>false) !== anchors) throw Error('Expected cancellation fallback');
      return recoverBoardPlane(cv,frame,anchors,()=>true).slice(3).map(box=>({x:box[0]+box[2]/2,y:box[1]+box[3]/2}));
    }""")
    assert any(abs(item["x"] - 279/680) < .03 and abs(item["y"] - 353/500) < .035 for item in result), result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True, help="Frozen detector benchmark JSON")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    previous = json.loads(args.previous.read_text(encoding="utf-8"))
    with serve({}) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", args=["--disable-gpu"])
        replay = Replay(browser, url, ROOT / ".cache")
        control(replay.page)
        replay.page.evaluate("""() => {
          if (document.querySelector('#plane-recovery').checked) throw Error('Expected the existing default');
          const recover = window.recoverBoardPlane;
          window.planarErrors = [];
          window.recoverBoardPlane = (...args) => {
            try { return recover(...args); } catch (error) {
              planarErrors.push(String(error)); throw error;
            }
          };
        }""")
        results = {}
        for name, original in previous["boards"].items():
            frame = {**original["frame"], "file": Path(original["frame"]["file"])}
            if frame["split"] not in ("dev", "test", "regression") or not frame["exhaustive"]:
                continue
            assert sha(frame["file"]) == frame["sha256"], name
            replay.prepare(frame)
            cases = {}
            for enabled in (False, True):
                replay.page.locator("#plane-recovery").evaluate("(input, checked) => {input.checked = checked;}", enabled)
                result = replay.call("baseline")
                cases["plane" if enabled else "current"] = {**result, "geometry": detection(frame, result["boxes"])}
            baseline = cases["current"]["boxes"]
            assert baseline == original["arms"]["baseline"]["boxes"], name
            assert cases["plane"]["boxes"][:len(baseline)] == baseline, name
            assert replay.page.evaluate("planarErrors") == [], name
            print(name, len(baseline), len(cases["plane"]["boxes"]), flush=True)
            results[name] = {"split": frame["split"], "cases": cases}
        edge = browser.version
        browser.close()
    summary = {}
    for split in ("dev", "test", "regression"):
        summary[split] = {}
        for arm in ("current", "plane"):
            rows = [row["cases"][arm] for row in results.values() if row["split"] == split]
            summary[split][arm] = {**totals([row["geometry"] for row in rows]), "timing": timing([r["ms"] for r in rows])}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"edge": edge, "summary": summary, "boards": results}, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
