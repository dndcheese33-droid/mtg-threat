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
    calls: [], reads: [], pending: [], streamCalls: 0, staleDetections: 0,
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
    replay.staleDetections++;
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
    expect(status).to_contain_text("2 outlines selected")
    with page.expect_file_chooser() as next_picker:
        page.locator("#outline-retake").tap()
    next_picker.value.set_files(chart_photo((84, 61, 219)))
    wait_for_scan(page, 2)
    page.locator("#outline-cancel").tap()
    expect(view).to_be_hidden()

    page.locator("#outline-photo-file").set_input_files(chart_photo())
    wait_for_scan(page, 3)
    page.evaluate("boxes => approvalReplay.resolve(boxes)", OUTLINES[:1])
    expect(identify).to_be_disabled()
    page.evaluate("boxes => approvalReplay.resolve(boxes)", OUTLINES)
    expect(status).to_contain_text("2 outlines selected")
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
    assert page.evaluate("approvalReplay.streamCalls === 0 && approvalReplay.staleDetections === 0")
    assert not errors, errors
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader-photo", type=Path, help="Board photo with one Sol Ring for a real ID replay")
    args = parser.parse_args()
    with serve({}) as url, sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", args=["--disable-gpu", "--renderer-process-limit=1"])
        try:
            simulated_approval(browser, url + "/index.html")
            print("One-pass photo capture, cutoff, retake, removal and exact-crop handoff verified.", flush=True)
            if args.reader_photo:
                for page_url in [url + "/index.html", (ROOT / "web/index.html").as_uri()]:
                    real_reader(browser, page_url, args.reader_photo)
                    print(f"Sol Ring identified from a Widest Sleeve Search crop on {page_url}", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
