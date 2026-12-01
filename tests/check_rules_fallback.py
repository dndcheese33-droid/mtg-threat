"""Measure actual Edge OCR on masked local card printings and Oracle-text controls."""

import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

from check_visible_rules import PRINTS, ROOT, image_fixture, use_cached_ocr


MASKED_PRINTS = {
    "Lightning Greaves": "4b8bfdd3-7c73-4d13-8a8d-50b6dd85fad3",
    "Swiftfoot Boots": "8b82753b-284c-44ba-9d48-d28913f02a5f",
    "Splinter Twin": "2f8f22fb-7291-4517-9b15-e98501f2856b",
    "Exquisite Blood": "2cba9d69-0a54-4a58-8d1a-25cca4f452a2",
    "Fierce Guardianship": "4c5ffa83-c88d-4f5d-851e-a642b229d596",
    "Rhystic Study": "043b2d30-a40f-4d47-933b-80544512f9c2",
}
CONTROLS = [
    {"condition": "generic_equip", "lines": ["Equipped creature gets +1/+1.", "Equip only as a sorcery."]},
    {"condition": "generic_draw_destroy", "lines": ["Draw a card.", "Destroy target creature."]},
    {"condition": "name_reference_only", "lines": ["Search your library for a card named Deadeye Navigator.",
                                                  "Put it into your hand, then shuffle."]},
]
DEADEYE = [
    {"name": "Deadeye Navigator", "condition": "rendered_oracle_self_name",
     "lines": ["As long as Deadeye Navigator is paired with another",
               "creature, each of those creatures has \"{1}{U}: Exile this",
               "creature, then return it to the battlefield under your control.\""]},
    {"name": "Deadeye Navigator", "condition": "rendered_oracle_partial_clause",
     "lines": ["As long as Deadeye Navigator is paired with another creature,",
               "each of those creatures has"]},
]


def masked_print(name, printing, perspective):
    source_path = ROOT / "data/card-images" / f"{printing}.jpg"
    with Image.open(source_path) as image:
        card = image.convert("RGB").resize((320, 448), Image.Resampling.LANCZOS)
    pixels = np.array(card)
    pixels[:round(card.height * .53), :] = (62, 70, 66)
    quad = None
    if perspective:
        source = np.float32([[0, 0], [319, 0], [319, 447], [0, 447]])
        planted = np.float32([[31, 32], [357, 13], [389, 466], [15, 475]])
        pixels = cv2.warpPerspective(pixels, cv2.getPerspectiveTransform(source, planted), (412, 506),
                                     borderValue=(97, 112, 87))
        pixels = cv2.GaussianBlur(np.uint8(np.clip(pixels.astype(np.float32) * .85 + 9, 0, 255)), (3, 3), .55)
        quad = (planted / np.float32([412, 506])).tolist()
    output = BytesIO()
    Image.fromarray(pixels).save(output, format="JPEG", quality=82 if perspective else 95)
    return {"name": name, "printing": printing, "condition": "covered_perspective" if perspective else "covered",
            "quad": quad, "image": "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")}


REPLAY = """async ({fixtures, textCases}) => {
  const catalog = window.MTG_CARD_CATALOG;
  const rows = [];
  function render(lines) {
    const frame = document.createElement('canvas');
    frame.width = 520;
    frame.height = 728;
    const ctx = frame.getContext('2d');
    ctx.fillStyle = '#3e4642';
    ctx.fillRect(0, 0, frame.width, frame.height);
    ctx.fillStyle = '#ece7dc';
    ctx.fillRect(30, 398, 460, 280);
    ctx.fillStyle = '#171215';
    ctx.font = '16px Georgia';
    lines.forEach((line, index) => ctx.fillText(line, 38, 434 + index * 29));
    return frame;
  }
  const warmStart = performance.now();
  const warm = await scanCardTitle(render(['Draw a card.']), catalog);
  const warmup_ms = +(performance.now() - warmStart).toFixed(2);
  let passes = [];
  const scan = window.scanCardTitle;
  window.scanCardTitle = async (photo, catalog, sleeveCrop, region) => {
    const casePasses = passes;
    const start = performance.now();
    const result = await scan(photo, catalog, sleeveCrop, region);
    casePasses.push({region: region || 'title', ms: +(performance.now() - start).toFixed(2),
      best: result[0]?.name || '', confirmed: Boolean(result[0]?.rulesConfirmed),
      confidence: result[0]?.ocrConfidence ?? null, rulesRead: result[0]?.rulesRead || ''});
    return result;
  };
  const boxFromQuad = quad => {
    if (!quad) return [0, 0, 1, 1];
    const xs = quad.map(point => point[0]), ys = quad.map(point => point[1]);
    const x = Math.min(...xs), y = Math.min(...ys);
    return Object.assign([x, y, Math.max(...xs)-x, Math.max(...ys)-y], {quad});
  };
  async function inspect(frame, box, meta) {
    passes = [];
    if (meta.partial) box.partial = meta.partial;
    const start = performance.now();
    const result = await recognizeCardBox(frame, box, catalog, true);
    rows.push({...meta, id: result.name, top5: result.candidates.map(row => row.name),
      ms: +(performance.now() - start).toFixed(2), ocr_passes: passes});
  }
  for (const {image, quad, ...meta} of fixtures) {
    const picture = new Image();
    picture.src = image;
    await picture.decode();
    const frame = document.createElement('canvas');
    frame.width = picture.width;
    frame.height = picture.height;
    frame.getContext('2d').drawImage(picture, 0, 0);
    await inspect(frame, boxFromQuad(quad), meta);
  }
  for (const {lines, ...meta} of textCases) await inspect(render(lines), [0, 0, 1, 1], meta);
  return {warmup_ms, warmup_candidates: warm.length, rows};
}"""


def replay(browser, fixtures, text_cases, baseline=None):
    start = perf_counter()
    page = browser.new_page()
    use_cached_ocr(page)
    page.goto((ROOT / "web/index.html").as_uri())
    if baseline:
        for filename in ("rules_text", "scan", "art", "live"):
            path = ROOT / ".cache" / f"{baseline}-{filename}.js"
            page.evaluate(path.read_text(encoding="utf-8"))
    result = page.evaluate(REPLAY, {"fixtures": fixtures, "textCases": text_cases})
    page.close()
    return {"wall_ms": round((perf_counter() - start) * 1000, 2), **result}


def check_selection_scans(browser):
    name = "Rhystic Study"
    printing = MASKED_PRINTS[name]
    image = ROOT / "data/card-images" / f"{printing}.jpg"
    whole = "data:image/jpeg;base64," + base64.b64encode(image.read_bytes()).decode("ascii")
    bottom = image_fixture(name, printing, "upright")["image"]
    page = browser.new_page()
    use_cached_ocr(page)
    page.goto((ROOT / "web/index.html").as_uri())
    cases = page.evaluate("""async ({whole, bottom}) => {
      const canvasFor = async src => {
        const image = new Image();
        image.src = src;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = image.width;
        canvas.height = image.height;
        canvas.getContext('2d').drawImage(image, 0, 0);
        return canvas;
      };
      const [fullCard, strip] = await Promise.all([canvasFor(whole), canvasFor(bottom)]);
      const passes = [];
      const scan = window.scanCardTitle;
      window.scanCardTitle = (...args) => {
        passes.push(args[3] || 'title');
        return scan(...args);
      };
      const inspect = async (frame, partial, quick = false) => {
        passes.length = 0;
        const box = Object.assign([0, 0, 1, 1], {partial, quad: [[0, 0], [1, 0], [1, 1], [0, 1]]});
        orientManualCardPart(frame, box);
        const result = await recognizeCardBox(frame, box, MTG_CARD_CATALOG, true, !quick, undefined, {manual: true, quick});
        const crop = await cardReviewCrop(result, frame, box);
        return {name: result.name, guess: result.candidates[0]?.name,
          rulesRead: result.candidates[0]?.rulesRead || '', passes: [...passes], wide: crop.width > crop.height};
      };
      return {quick: await inspect(fullCard, undefined, true), full: await inspect(fullCard),
        bottom: await inspect(fullCard, 'visible-rules'), strip: await inspect(strip, 'visible-rules'),
        top: await inspect(fullCard, 'visible-art')};
    }""", {"whole": whole, "bottom": bottom})
    page.close()
    assert cases["quick"]["name"] == name and cases["quick"]["passes"] == [], cases["quick"]
    assert cases["full"]["name"] == name and cases["full"]["passes"].count("rules") == 1, cases["full"]
    for key in ("bottom", "strip"):
        case = cases[key]
        assert case["wide"] and case["guess"] == name and case["rulesRead"], case
        assert case["passes"] == ["visible-rules"], case
    assert cases["top"]["wide"] and cases["top"]["guess"] == name, cases["top"]
    assert cases["top"]["passes"] == ["visible-top"], cases["top"]


def summary(rows):
    metrics = {}
    groups = {
        "covered_prints": [row for row in rows if row["condition"].startswith("covered")],
        "visible_rules_prints": [row for row in rows if row.get("partial")],
        "rendered_deadeye": [row for row in rows if row.get("name") == "Deadeye Navigator"],
        "generic_controls": [row for row in rows if not row.get("name")],
    }
    for name, group in groups.items():
        if not group:
            continue
        metrics[name] = {
            "queries": len(group),
            "identified": sum(bool(row.get("name")) and row["id"] == row["name"] for row in group),
            "wrong": sum(bool(row["id"]) and row["id"] != row.get("name") for row in group),
            "top1": sum(bool(row.get("name")) and row["top5"][:1] == [row["name"]] for row in group),
            "top5": sum(bool(row.get("name")) and row["name"] in row["top5"] for row in group),
            "median_ms": round(median(row["ms"] for row in group), 2),
        }
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    before = parser.add_mutually_exclusive_group()
    before.add_argument("--baseline", help="Compare with a prefix for rules_text/scan/art/live.js snapshots under .cache.")
    before.add_argument("--before-report", type=Path, help="Reuse a prior baseline replay with the same fixtures.")
    parser.add_argument("--set", choices=("all", "masked", "deadeye"), default="all")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    fixtures = []
    if args.set != "deadeye":
        fixtures.extend(masked_print(name, printing, perspective) for name, printing in MASKED_PRINTS.items()
                        for perspective in (False, True))
    if args.set == "all":
        fixtures.extend(dict(image_fixture(name, printings[0], condition), partial="visible-rules")
                        for name, printings in PRINTS["final"].items() for condition in ("upright", "perspective"))
    text_cases = [] if args.set == "masked" else DEADEYE + CONTROLS
    runs = {"baseline": json.loads(args.before_report.read_text(encoding="utf-8"))} if args.before_report else {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        if args.baseline:
            runs["baseline"] = replay(browser, fixtures, text_cases, args.baseline)
        runs["current"] = replay(browser, fixtures, text_cases)
        if args.set == "all":
            check_selection_scans(browser)
        browser.close()
    if "baseline" in runs:
        def keys(rows):
            return [(row.get("name"), row.get("printing"), row["condition"], row.get("partial")) for row in rows]

        if keys(runs["baseline"]["rows"]) != keys(runs["current"]["rows"]):
            parser.error("Baseline fixtures differ from the current replay.")
    metrics = {name: summary(run["rows"]) for name, run in runs.items()}
    report = {
        "protocol": "Actual local Edge Tesseract OCR on fixed printed card fixtures with the upper 53% masked, "
                    "or explicit rules strips. Deadeye tests render its local Oracle text because its print image was "
                    "not available locally. Controls are synthetic. No OCR responses were stubbed.",
        "timing": "Recognition time starts before recognizeCardBox and includes image matching and OCR. Page setup "
                  "and separate OCR model warm-up are excluded from per-case metrics but included in wall_ms.",
        "metrics": metrics,
        "runs": runs,
    }
    print(json.dumps({"metrics": metrics, "wall_ms": {label: run["wall_ms"] for label, run in runs.items()}}, indent=2))
    if args.output:
        output = args.output.resolve()
        if not output.is_relative_to(ROOT):
            parser.error("The report path must be in the repository.")
        with output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
            handle.write("\n")
    current = metrics["current"]
    assert all(not cases["wrong"] for cases in current.values()), "OCR confirmed a wrong identity."
    if deadeye := current.get("rendered_deadeye"):
        assert deadeye["identified"] == deadeye["queries"], "The rendered self-name must confirm Deadeye Navigator."
    if covered := current.get("covered_prints"):
        assert covered["top5"] > 0, "Rules fallback must surface candidates from actual covered printings."


if __name__ == "__main__":
    main()
