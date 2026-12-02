"""Replay one board photo from the main scanner through card review."""

import argparse
from io import BytesIO
from pathlib import Path
import sys

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from benchmark_board_quads import serve


REPLAY = """() => {
  const replay = window.approvalReplay = {
    calls: [], reads: [], pending: [], streamCalls: 0, staleDetections: 0, splits: 0,
    resolve(boxes) { this.pending.shift()(boxes); },
  };
  if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = async () => {
    replay.streamCalls++;
    throw new Error('Unexpected stream request');
  };
  window.createBoardScanWorker = () => null;
  window.blackBoardDetect = (frame, {mode,cutoff}) => new Promise(resolve => {
    replay.calls.push({mode,cutoff,size:[frame.width,frame.height]});
    replay.pending.push(resolve);
  });
  window.detectCardBoxes = window.detectBoardPhotoBoxes = async () => {
    replay.staleDetections++;
    return [];
  };
  window.splitVisibleCards = async (_, box) => {
    replay.splits++;
    return [box];
  };
  window.recognizeCardBox = async (frame, box, catalog, ocr, expanded, turns, options) => {
    const pixel = [...frame.getContext('2d').getImageData(3,3,1,1).data];
    replay.reads.push({quad:box.quad, partial:box.partial, visibility:box.corner_visibility, pixel,
      size:[frame.width,frame.height], manual:options.manual});
    const name = 'Sol Ring';
    return {name,candidates:[{name,score:.97}]};
  };
}"""

OUTLINES = [
    {"score": .82, "quad": [[.16, .20], [.33, .20], [.33, .50], [.16, .50]], "corner_visibility": [1, 1, 0, 1]},
    {"score": .70, "quad": [[.58, .19], [.75, .19], [.75, .49], [.58, .49]]},
    {"score": .45, "quad": [[.59, .58], [.76, .58], [.76, .85], [.59, .85]]},
]
PIXELS = (219, 117, 40)


def chart_photo(color=PIXELS):
    output = BytesIO()
    Image.new("RGB", (640, 480), color).save(output, "PNG")
    return {"name": "board.png", "mimeType": "image/png", "buffer": output.getvalue()}


def tap_quad(page, quad):
    x, y = [sum(point[i] for point in quad) / 4 for i in (0, 1)]
    area = page.locator("#outline-preview").bounding_box()
    scale = min(area["width"] / 640, area["height"] / 480)
    page.touchscreen.tap(area["x"] + (area["width"] - 640 * scale) / 2 + x * 640 * scale,
                         area["y"] + (area["height"] - 480 * scale) / 2 + y * 480 * scale)


def wait_for_scan(page, count):
    page.wait_for_function("n => approvalReplay.calls.length >= n", arg=count)


def phone_page(browser, url):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page.route("https://**", lambda route: route.abort())
    page.goto(url)
    return page


def simulated_approval(browser, url):
    page = phone_page(browser, url)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.evaluate(REPLAY)
    capture = page.locator("#outline-camera-file")
    expect(capture).to_have_attribute("capture", "environment")
    with page.expect_file_chooser() as capture_picker:
        page.get_by_role("button", name="Scan board", exact=True).tap()
    capture_picker.value.set_files(chart_photo())
    view = page.locator("#outline-photo-view")
    status = page.locator("#outline-scan-status")
    identify = page.locator("#outline-identify")
    cutoff = page.locator("#outline-cutoff")
    expect(view).to_be_visible()
    expect(page.locator("#camera-view")).to_be_hidden()
    expect(identify).to_be_disabled()
    wait_for_scan(page, 1)
    page.evaluate("boxes => approvalReplay.resolve(boxes)", OUTLINES)
    expect(cutoff).to_have_value("4")
    expect(status).to_contain_text("3 outlines selected")
    cutoff.fill("60")
    expect(status).to_contain_text("2 outlines selected")
    with page.expect_file_chooser() as next_picker:
        page.locator("#outline-retake").tap()
    next_picker.value.set_files(chart_photo((84, 61, 219)))
    wait_for_scan(page, 2)
    expect(cutoff).to_have_value("4")
    page.locator("#outline-cancel").tap()
    expect(view).to_be_hidden()

    page.locator("#outline-photo-file").set_input_files(chart_photo())
    wait_for_scan(page, 3)
    page.evaluate("boxes => approvalReplay.resolve(boxes)", OUTLINES[:1])
    expect(identify).to_be_disabled()
    page.evaluate("boxes => approvalReplay.resolve(boxes)", OUTLINES)
    expect(status).to_contain_text("3 outlines selected")
    cutoff.fill("90")
    expect(identify).to_be_disabled()
    cutoff.fill("40")
    expect(status).to_contain_text("3 outlines selected")
    tap_quad(page, OUTLINES[1]["quad"])
    expect(status).to_contain_text("2 outlines selected")
    page.locator("#outline-undo").tap()
    expect(status).to_contain_text("3 outlines selected")
    tap_quad(page, OUTLINES[1]["quad"])
    cutoff.fill("60")
    expect(status).to_contain_text("1 outline selected")

    assert page.evaluate("approvalReplay.calls") == [
        {"mode": "edge-widest", "cutoff": .04, "size": [640, 480]}
    ] * 3
    assert page.evaluate("approvalReplay.reads.length") == 0
    page.locator("#scan-zone").evaluate("(select) => { select.value = 'graveyard'; }")
    identify.tap()
    expect(view).to_be_hidden()
    expect(page.locator("#cards")).to_have_value("Sol Ring")
    assert page.evaluate("approvalReplay.reads") == [
        {"quad": OUTLINES[0]["quad"], "size": [640, 480], "manual": True,
         "partial": None, "visibility": [1, 1, 0, 1], "pixel": [*PIXELS, 255]}
    ]
    assert page.evaluate("approvalReplay.streamCalls === 0 && approvalReplay.staleDetections === 1 && approvalReplay.splits === 1")
    assert not errors, errors
    page.close()


def adjustable_scan_area(browser, url):
    page = phone_page(browser, url)
    page.evaluate(REPLAY)
    page.locator("#outline-photo-file").set_input_files(chart_photo())
    wait_for_scan(page, 1)
    page.evaluate("boxes => approvalReplay.resolve(boxes)", OUTLINES)
    status = page.locator("#outline-scan-status")
    page.locator("#outline-cutoff").fill("60")
    expect(status).to_contain_text("2 outlines selected")
    adjust = page.locator("#outline-area")
    identify = page.locator("#outline-identify")
    preview = page.locator("#outline-preview").bounding_box()
    touch = page.context.new_cdp_session(page)

    def drag(x, y, dx, dy):
        touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        touch.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x + dx, "y": y + dy}]})
        touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    def narrow_scan_area():
        adjust.press("Enter")
        expect(adjust).to_have_text("Done adjusting")
        expect(identify).to_be_disabled()
        left = page.get_by_role("button", name="Board area top left corner")
        expect(left).to_be_focused()
        left_x = left.bounding_box()["x"]
        left.press("ArrowRight")
        assert abs(left.bounding_box()["x"] - left_x - 1) < .1
        width = min(preview["width"], preview["height"] * 640 / 480)
        for corner in ("top right", "bottom right"):
            handle = page.get_by_role("button", name=f"Board area {corner} corner").bounding_box()
            drag(handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2, -.46 * width, 0)
        left_y = left.bounding_box()["y"]
        drag(preview["x"] + .28 * preview["width"], preview["y"] + .48 * preview["height"], 0, 5)
        assert abs(left.bounding_box()["y"] - left_y - 5) < 1
        adjust.tap()
        expect(left).to_be_hidden()
        expect(status).to_contain_text("1 outline selected")

    narrow_scan_area()
    page.get_by_role("button", name="Use full photo", exact=True).tap()
    expect(status).to_contain_text("2 outlines selected")
    narrow_scan_area()
    page.evaluate("""quad => {
      window.detectCardBoxes = async () => [[.16,.20,.60,.30]];
      window.splitVisibleCards = async (_, box) => {
        approvalReplay.splits++;
        return box.quad ? [box] : [
          Object.assign([.16,.20,.17,.30], {quad, stackFace:true, corner_visibility:[1,1,0,1]}),
          Object.assign([.58,.20,.17,.08], {partial:'visible-title'}),
        ];
      };
    }""", OUTLINES[0]["quad"])
    identify.tap()
    expect(page.locator("#cards")).to_have_value("Sol Ring")
    assert page.evaluate("approvalReplay.splits") == 2
    assert page.evaluate("approvalReplay.reads") == [
        {"quad": OUTLINES[0]["quad"], "size": [640, 480], "manual": True,
         "partial": None, "visibility": [1, 1, 0, 1], "pixel": [*PIXELS, 255]}
    ]
    page.close()


def full_cards_first(browser, url):
    page = phone_page(browser, url)
    page.evaluate(REPLAY)
    page.evaluate("""() => {
      window.scanLayout.forBoard = () => () => '';
      const outline = (x, y, w, h, partial) => ({
        score: .95, quad: [[x,y], [x+w,y], [x+w,y+h], [x,y+h]], partial,
      });
      window.orderOutlines = [
        outline(.09, .24, .19, .15), // Mostly inside the confirmed full card.
        outline(.12, .34, .19, .16, 'attachment-rules'), // Rules box inside the confirmed card.
        outline(.12, .50, .19, .15, 'visible-rules'), // Exposed attachment.
        outline(.54, .25, .16, .09, 'visible-art'), // Inside an uncertain full card.
        outline(.55, .34, .14, .23), // Untyped portrait-shaped crop inside the uncertain card.
        outline(.13, .71, .22, .06), // Untyped, visibly wide strip.
        outline(.76, .22, .14, .06, 'visible-art'), // Inside the tapped full card.
        outline(.72, .72, .24, .21), // Sideways-shaped region with a weak full read.
        outline(.11, .17, .21, .35),
        outline(.52, .17, .21, .35),
        outline(.74, .18, .19, .18),
      ];
      const names = new Map([
        [.09, 'Island'], [.12, 'Lightning Greaves'], [.54, 'Moonring Mirror'],
        [.13, 'Command Tower'], [.11, 'Sol Ring'], [.52, 'Memory Jar'], [.74, 'Caged Sun'], [.55, 'Mox Amber'],
      ]);
      window.regionReads = [];
      window.recognizeCardBox = async (_, box, catalog, ocr, expanded, turns, {manual}) => {
        regionReads.push([box[0], box.partial || '', manual]);
        if (box[0] === .72) return {name: '', candidates: box.partial ?
          [{name: 'Lantern of Insight', score: .69}] : [{name: 'Mind Stone', score: .81}]};
        const name = names.get(box[0]), score = box[0] === .52 ? .72 : box[0] === .55 ? .88 : .95;
        return {name: score >= .90 ? name : '', candidates: [{name, score}]};
      };
    }""")
    assert page.evaluate("""() => {
      const rotated = Object.assign([.20,.20,.50,.50], {quad: [[.45,.20],[.70,.45],[.45,.70],[.20,.45]]});
      return cardRegion.mostlyWithin([.34,.45,.22,.03], rotated) &&
        !cardRegion.mostlyWithin([.21,.21,.10,.03], rotated);
    }""")
    page.locator("#outline-photo-file").set_input_files(chart_photo())
    wait_for_scan(page, 1)
    page.evaluate("approvalReplay.resolve(orderOutlines)")
    page.locator("#outline-identify").tap()
    expect(page.locator("#cards")).to_have_value(
        "Sol Ring\nMemory Jar\nCaged Sun\nLightning Greaves\nMoonring Mirror\nMox Amber\nCommand Tower\nMind Stone"
    )
    assert page.evaluate("regionReads") == [
        [.11, "", True], [.52, "", True], [.72, "", True], [.74, "", True], [.12, "attachment-rules", True],
        [.54, "visible-art", True], [.55, "visible-wide", True], [.13, "visible-wide", True], [.72, "visible-wide", True],
    ]
    expect(page.locator("#suggestions h3")).to_have_text("Best guess: Mind Stone")
    page.get_by_role("button", name="Review Memory Jar", exact=True).tap()
    page.get_by_role("button", name="Memory Jar", exact=True).tap()
    expect(page.get_by_role("button", name="Edit Memory Jar", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Edit Moonring Mirror", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Review possible Mox Amber from scan", exact=True)).to_have_count(0)
    expect(page.locator("#cards")).to_have_value(
        "Sol Ring\nMemory Jar\nCaged Sun\nLightning Greaves\nCommand Tower\nMind Stone"
    )
    page.close()


def real_reader(browser, url, photo):
    page = phone_page(browser, url)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.locator("#outline-photo-file").set_input_files(photo)
    identify = page.locator("#outline-identify")
    expect(identify).to_be_enabled(timeout=45000)
    identify.tap()
    expect(page.locator("#cards")).to_have_value("Sol Ring", timeout=45000)
    assert not errors, errors
    page.close()


def readiness_piles_and_attachments(browser, url):
    page = phone_page(browser, url)
    assert page.evaluate("""() => cardRegion.belowCard({width:640,height:480},
      [.52,.83,.14,.09], [.47,.64,.20,.19])""")
    page.evaluate(REPLAY)
    page.evaluate("""() => {
      const outline = (x, y, w, h, partial) => ({
        score: .95, quad: [[x,y], [x+w,y], [x+w,y+h], [x,y+h]], partial,
      });
      const box = (x, y, w, h, attrs) =>
        Object.assign([x,y,w,h], {quad: outline(x,y,w,h).quad}, attrs);
      window.fixtureOutlines = [
        outline(.20,.12,.18,.46), outline(.205,.46,.17,.12), // Attachment inside an elongated outline.
        outline(.52,.10,.15,.28), // Upright land.
        outline(.47,.66,.20,.19), outline(.72,.66,.20,.19), // Tapped land and creature.
        outline(.75,.08,.13,.39), // Approved pile.
      ];
      window.splitVisibleCards = async (_, region) => region[0] < .74 || region[1] > .20 ? [region] : [
        box(.75,.08,.13,.15,{partial:'visible-title',stackInverted:false}),
        box(.75,.23,.13,.24,{stackFace:true,stackInverted:false}),
      ];
      window.scanLayout.forBoard = () => region => region.partial === 'attachment-rules' ? 'attached' : '';
      window.fixtureReads = [];
      window.recognizeCardBox = async (_, region, catalog, ocr, expanded, turns, options) => {
        fixtureReads.push({partial: region.partial || '', ocr, section: options.model?.section || '',
          board: options.boardOrientation, height: region[3]});
        const name = region.partial === 'attachment-rules' ? 'Lightning Greaves' :
          region[0] < .30 ? 'Grizzly Bears' : region[1] > .6 ? (region[0] < .6 ? 'Forest' : 'Llanowar Elves') :
          region[0] < .7 ? 'Plains' : 'Mountain';
        return {name, candidates:[{name,score:1}]};
      };
    }""")
    page.locator("#outline-photo-file").set_input_files(chart_photo())
    wait_for_scan(page, 1)
    page.evaluate("approvalReplay.resolve(fixtureOutlines)")
    page.locator("#outline-identify").tap()
    expect(page.get_by_role("button", name="Edit Lightning Greaves", exact=True)).to_be_visible()
    assert set(page.locator("#cards").input_value().splitlines()) == {
        "Grizzly Bears", "Plains", "Forest", "Llanowar Elves", "2 × Mountain", "Lightning Greaves",
    }
    reads = page.evaluate("fixtureReads")
    assert abs(reads[0]["height"] - .34) < .001 and reads[0]["board"]
    assert any(read["partial"] == "visible-title" and read["ocr"] for read in reads)
    assert any(read["partial"] == "attachment-rules" and read["section"] == "attached" and read["ocr"] for read in reads)
    page.get_by_role("button", name="Edit Llanowar Elves", exact=True).tap()
    expect(page.get_by_role("button", name="Untapped", exact=True)).to_be_visible()
    page.locator("#analyze").tap()
    expect(page.locator("#results .threat-stats")).to_contain_text("3 estimated land mana")
    expect(page.locator("#results .threat-stats")).to_contain_text("2 potential blockers")
    expect(page.locator("#table-results .threat-stats")).to_contain_text("2 potential blockers")
    page.get_by_role("button", name="Untapped", exact=True).tap()
    expect(page.get_by_role("button", name="Tapped", exact=True)).to_be_visible()
    page.locator("#analyze").tap()
    expect(page.locator("#results .threat-stats")).to_contain_text("1 potential blocker")
    page.close()


def board_reads_orientation(browser, url):
    page = phone_page(browser, url)
    got = page.evaluate("""async () => {
      const seen = [];
      const isUpright = crop => {
        const ctx = crop.getContext('2d');
        return ctx.getImageData(crop.width / 2, 4, 1, 1).data[0] > 200;
      };
      const candidate = {name: 'Sol Ring', score: .96};
      window.matchCard = async crop => {
        const upright = isUpright(crop);
        seen.push(upright);
        return {name: upright ? candidate.name : '', candidates: upright ? [candidate] : []};
      };
      window.matchCardArtwork = async crop => isUpright(crop) ? [candidate] : [];
      window.matchTokenArtwork = () => [];
      const cases = [];
      for (const side of ['top', 'left', 'right', 'bottom']) {
        const frame = document.createElement('canvas');
        const horizontal = ['left','right'].includes(side);
        frame.width = horizontal ? 140 : 100;
        frame.height = horizontal ? 100 : 140;
        const ctx = frame.getContext('2d');
        ctx.fillStyle = 'red';
        if (horizontal) ctx.fillRect(side === 'left' ? 0 : 120, 0, 20, 100);
        else ctx.fillRect(0, side === 'top' ? 0 : 120, 100, 20);
        seen.length = 0;
        const box = [0,0,1,1];
        const result = await recognizeCardBox(frame, box, [], false, false, undefined, {boardOrientation:true});
        cases.push([result.name, boardCardIsTapped(frame, box), [...seen]]);
      }
      return cases;
    }""")
    assert got == [
        ["Sol Ring", False, [True]], ["Sol Ring", True, [True]], ["Sol Ring", True, [False, True]], ["", False, [False]],
    ], got
    page.close()


def adjustable_board_rows(browser, url):
    page = phone_page(browser, url)
    page.evaluate(REPLAY)
    page.evaluate("""() => {
      window.rowReads = [];
      const recognize = window.recognizeCardBox;
      window.recognizeCardBox = (...args) => {
        rowReads.push(args.at(-1).model?.section);
        return recognize(...args);
      };
    }""")
    page.locator("#outline-photo-file").set_input_files(chart_photo())
    wait_for_scan(page, 1)
    page.evaluate("boxes => approvalReplay.resolve(boxes)", [{**box, "score": .9} for box in OUTLINES])
    expect(page.locator("#outline-scan-status")).to_contain_text("3 outlines selected")
    adjust = page.locator("#outline-area")
    adjust.click()
    left = page.get_by_role("button", name="Upper divider left end")
    right = page.get_by_role("button", name="Upper divider right end")
    right_y = right.bounding_box()["y"]
    point = left.bounding_box()
    x, y = point["x"] + point["width"] / 2, point["y"] + point["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + 43, steps=4)
    page.mouse.up()
    assert left.bounding_box()["y"] > point["y"] + 40
    assert abs(right.bounding_box()["y"] - right_y) < .1
    for _ in range(3):
        right.press("Shift+ArrowUp")
    assert abs(right.bounding_box()["y"] - right_y + 30) < .1
    adjust.click()
    expect(left).to_be_hidden()
    page.locator("#outline-identify").click()
    page.wait_for_function("rowReads.length === 3")
    reads = page.evaluate("rowReads")
    assert reads == ["upper", "middle", "lower"], reads
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader-photo", type=Path, help="Board photo with one Sol Ring for a real ID replay")
    args = parser.parse_args()
    with serve({}) as url, sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", args=["--disable-gpu", "--renderer-process-limit=1"])
        try:
            simulated_approval(browser, url + "/index.html")
            adjustable_scan_area(browser, url + "/index.html")
            adjustable_board_rows(browser, url + "/index.html")
            full_cards_first(browser, url + "/index.html")
            readiness_piles_and_attachments(browser, url + "/index.html")
            board_reads_orientation(browser, url + "/index.html")
            print("Board capture, scan area, cutoff, retake, removal and exact-crop handoff verified.", flush=True)
            if args.reader_photo:
                for page_url in [url + "/index.html", (ROOT / "web/index.html").as_uri()]:
                    real_reader(browser, page_url, args.reader_photo)
                    print(f"Sol Ring identified from a Widest Sleeve Search crop on {page_url}", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
