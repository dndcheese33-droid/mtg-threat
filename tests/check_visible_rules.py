"""Replay printed Equipment and Aura bottoms through the local browser OCR fixture."""

import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
from statistics import median

import cv2
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
PRINTS = {
    "dev": {
        "Lightning Greaves": ["3008696b-f89c-40e3-a437-22c95ef337fb"],
        "Swiftfoot Boots": ["bc89db46-0df6-4ce1-b162-233f5fe1b554"],
        "Splinter Twin": ["580fbbf8-ba7e-4889-a5ea-d066f3ea8cea"],
    },
    "final": {
        "Lightning Greaves": ["59cb10b3-6856-4355-94a7-a14c516887d5", "4b8bfdd3-7c73-4d13-8a8d-50b6dd85fad3"],
        "Swiftfoot Boots": ["8b82753b-284c-44ba-9d48-d28913f02a5f", "46d405a1-f951-4043-97bf-887e4fa388ad"],
        "Splinter Twin": ["2f8f22fb-7291-4517-9b15-e98501f2856b", "a0c1323f-d468-4d8a-beed-5077d91b86d9"],
    },
}
OCR_RUNTIME = ROOT / ".cache/title-ocr-runtime"
TYPE_LINE = .56


def image_fixture(name, printing, condition):
    path = ROOT / "data/card-images" / f"{printing}.jpg"
    with Image.open(path) as image:
        bottom = image.convert("RGB").crop((0, round(image.height * TYPE_LINE), image.width, image.height))
    width, height = bottom.size
    if condition == "perspective":
        # Never include pixels above the top of the type line.
        w, h = 355, round(height * 355 / width)
        quad = np.float32([[20, 28], [369, 12], [365, h + 32], [11, h + 15]])
        source = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
        board = cv2.warpPerspective(np.asarray(bottom), cv2.getPerspectiveTransform(source, quad), (w + 36, h + 45),
                                    borderValue=(73, 65, 55))
        board = np.uint8(np.clip(board.astype(np.float32) * .88 + 8, 0, 255))
        bottom = Image.fromarray(cv2.GaussianBlur(board, (3, 3), .6))
        quad = (quad / np.float32(bottom.size)).tolist()
    else:
        quad = None
    encoded = BytesIO()
    bottom.save(encoded, format="JPEG", quality=78 if quad else 94)
    return {"name": name, "printing": printing, "condition": condition, "quad": quad,
            "image": "data:image/jpeg;base64," + base64.b64encode(encoded.getvalue()).decode("ascii")}


CONTROLS = {
    "equipment_header_only": ["Artifact — Equipment"],
    "ambiguous_equipment": ["Artifact — Equipment", "Equipped creature gets +1/+1.", "Equip only as a sorcery."],
    "aura_header_and_target_only": ["Enchantment — Aura", "Enchant creature"],
    "ambiguous_aura": ["Enchantment — Aura", "Enchanted creature gets +2/+2.", "Enchant creature"],
}


REPLAY = """async ({fixtures, controls}) => {
  const catalog = window.MTG_CARD_CATALOG;
  const rows = [];
  async function inspect(frame, box, meta) {
    box.partial = 'visible-rules';
    const start = performance.now();
    const result = await recognizeCardBox(frame, box, catalog, true);
    rows.push({...meta, id: result.name, top5: result.candidates.map(row => row.name),
      confidence: result.candidates[0]?.ocrConfidence ?? null, ms: +(performance.now() - start).toFixed(2)});
  }
  for (const {image, quad, ...meta} of fixtures) {
    const picture = new Image();
    picture.src = image;
    await picture.decode();
    const frame = document.createElement('canvas');
    frame.width = picture.width;
    frame.height = picture.height;
    frame.getContext('2d').drawImage(picture, 0, 0);
    let box = [0, 0, 1, 1];
    if (quad) {
      const xs = quad.map(point => point[0]), ys = quad.map(point => point[1]);
      const x = Math.min(...xs), y = Math.min(...ys);
      box = [x, y, Math.max(...xs)-x, Math.max(...ys)-y];
      box.quad = quad;
    }
    await inspect(frame, box, meta);
  }
  for (const [condition, lines] of Object.entries(controls)) {
    const frame = document.createElement('canvas');
    frame.width = 480;
    frame.height = 320;
    const context = frame.getContext('2d');
    context.fillStyle = '#ddd4c9';
    context.fillRect(0, 0, 480, 320);
    context.fillStyle = '#171215';
    context.font = '23px Georgia';
    for (const [index, line] of lines.entries()) context.fillText(line, 38, 38 + index * 39);
    await inspect(frame, [0, 0, 1, 1], {condition});
  }
  return rows;
}"""


def use_cached_ocr(page):
    page.route("https://**", lambda route: route.abort())

    def serve_local(route):
        filename = route.request.url.rsplit("/", 1)[-1]
        path = OCR_RUNTIME / filename
        if not path.is_file():
            route.abort()
            return
        mime = "text/javascript" if path.suffix == ".js" else "application/octet-stream"
        route.fulfill(path=path, headers={"Access-Control-Allow-Origin": "*", "Content-Type": mime})

    page.route("https://cdn.jsdelivr.net/npm/**", serve_local)


def check_bottom_photo_uploads(browser):
    indexed_prints = {
        "Lightning Greaves": "659ef698-96ea-4fa9-b63c-0da93a2d1e78",
        "Swiftfoot Boots": "3b69b12e-ef29-455c-8939-eacf44c6c3f6",
        "Splinter Twin": "580fbbf8-ba7e-4889-a5ea-d066f3ea8cea",
    }
    page = browser.new_page()
    use_cached_ocr(page)
    page.goto((ROOT / "web/index.html").as_uri())
    page.locator("#scan-tools summary").click()
    page.evaluate("""() => {
      window.bottomReads = [];
      window.rulesPasses = [];
      const scan = window.scanCardTitle;
      window.scanCardTitle = (...args) => {
        window.rulesPasses.push(args[3]);
        return scan(...args);
      };
      const recognize = window.recognizeCardBox;
      window.recognizeCardBox = async (frame, box, catalog, ocr, ...args) => {
        const result = await recognize(frame, box, catalog, ocr && window.enableBottomOCR, ...args);
        if (box.partial === 'attachment-rules') window.bottomReads.push(result);
        return result;
      };
    }""")
    for ocr, framing in ((False, "half"), (False, "tight"), (False, "strip"), (True, "strip")):
        page.evaluate("enabled => { window.enableBottomOCR = enabled; }", ocr)
        for name, printing in indexed_prints.items():
            if framing == "strip":
                fixture = image_fixture(name, printing, "upright")
                encoded = base64.b64decode(fixture["image"].split(",", 1)[1])
            else:
                with Image.open(ROOT / "data/card-images" / f"{printing}.jpg") as source:
                    width, height = source.size
                    bounds = (0, round(height / 2), width, height) if framing == "half" else (
                        round(.1 * width), round(129 / 224 * height), round(.9 * width), round(194 / 224 * height))
                    buffer = BytesIO()
                    source.crop(bounds).convert("RGB").save(buffer, "JPEG", quality=94)
                    encoded = buffer.getvalue()
            page.evaluate("window.bottomReads = []; window.rulesPasses = []")
            page.locator("#upload").set_input_files({
                "name": "bottom.jpg", "mimeType": "image/jpeg",
                "buffer": encoded,
            })
            page.wait_for_function("window.bottomReads.length > 0", timeout=20000)
            lead = page.evaluate("window.bottomReads.at(-1).candidates[0]")
            assert lead and lead["name"] == name, (framing, ocr, name, lead)
            if not ocr:
                if framing == "tight":
                    assert lead["referenceBounds"][0::2] == [.1, .8], lead
                    assert lead["sampleBounds"] == [0, 0, 1, 1], lead
                else:
                    left, top, width, height = lead["referenceBounds"]
                    assert (left, top, width) == (0, TYPE_LINE, 1) and abs(top + height - 1) < .001, lead
                    left, top, width, height = lead["sampleBounds"]
                    assert (left, width) == (0, 1) and abs(top + height - 1) < .001, lead
                    assert (top < .01 if framing == "strip" else .08 < top < .17), lead
            assert page.evaluate("window.rulesPasses") == (["attachment-rules"] if ocr else [])
            if ocr and name == "Splinter Twin":
                assert "enchant" in lead.get("rulesRead", "").lower(), lead
            page.locator("#add-manual-card").wait_for()
    page.close()


def replay(browser, fixtures, baseline):
    page = browser.new_page()
    use_cached_ocr(page)
    page.goto((ROOT / "web/index.html").as_uri())
    if baseline:
        rules_snapshot = ROOT / ".cache/rules-fallback-baseline-rules_text.js"
        page.evaluate(rules_snapshot.read_text(encoding="utf-8"))
        for name in ("scan", "live"):
            path = ROOT / f".cache/bottom-rules-baseline-{name}.js"
            page.evaluate(path.read_text(encoding="utf-8"))
    rows = page.evaluate(REPLAY, {"fixtures": fixtures, "controls": CONTROLS})
    page.close()
    return rows


def summary(rows):
    targets = [row for row in rows if row.get("name")]
    controls = [row for row in rows if not row.get("name")]
    metrics = {"targets": len(targets), "controls": len(controls), "controls_auto_named": sum(bool(row["id"]) for row in controls)}
    for condition in ("all", "upright", "perspective"):
        group = [row for row in targets if condition in ("all", row["condition"])]
        metrics[condition] = {"queries": len(group), "identified": sum(row["id"] == row["name"] for row in group),
                              "wrong": sum(bool(row["id"]) and row["id"] != row["name"] for row in group),
                              "top1": sum(row["top5"][:1] == [row["name"]] for row in group),
                              "top5": sum(row["name"] in row["top5"] for row in group),
                              "median_ms": round(median(row["ms"] for row in group), 2)}
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=tuple(PRINTS), default="final")
    parser.add_argument("--baseline", action="store_true", help="Compare original code snapshots in .cache.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    fixtures = [image_fixture(name, printing, condition) for name, printings in PRINTS[args.split].items()
                for printing in printings for condition in ("upright", "perspective")]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        check_bottom_photo_uploads(browser)
        runs = {"baseline": replay(browser, fixtures, True)} if args.baseline else {}
        runs["current"] = replay(browser, fixtures, False)
        browser.close()
    metrics = {name: summary(rows) for name, rows in runs.items()}
    asset = (ROOT / "web/data/attachment_rules.js").read_text(encoding="utf-8")
    reference = json.loads(asset.partition(" = ")[2].strip().removesuffix(";"))
    report = {"split": args.split,
              "corpus": {"faces": len(reference), "names": len({name for name, _, _ in reference})},
              "protocol": "Fixed locally cached printings, cropped below the art. Perspective renders use planted quads, dimming, blur and JPEG compression. The baseline and current implementation share input crops and the cached OCR runtime. Runtime includes OCR and any cold start.",
              "metrics": metrics, "cases": runs}
    print(json.dumps(report, indent=2))
    if args.output:
        output = args.output.resolve()
        if not output.is_relative_to(ROOT):
            parser.error("The report path must be in the repository.")
        with output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
            handle.write("\n")
    assert metrics["current"]["controls_auto_named"] == 0, "Generic text must not confirm an identity."
    assert metrics["current"]["all"]["wrong"] == 0, "Partial recognition confirmed a wrong identity."
    for name in PRINTS[args.split]:
        assert any(row.get("name") == name and row["top5"][:1] == [name] for row in runs["current"]), name


if __name__ == "__main__":
    main()
