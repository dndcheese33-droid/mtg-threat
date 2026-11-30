"""Exercise the main board scanner from a camera stream through card review."""

import argparse
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from benchmark_board_quads import photo_url, serve


CAMERA = """async ({photo, simulated}) => {
  const image = photo ? new Image() : null;
  if (image) {
    image.src = photo;
    await image.decode();
  }
  const replay = window.approvalReplay = {
    calls: [], reads: [], pending: [], tracks: [], staleDetections: 0,
    pixels: '#db7528',
    resolve(boxes) { this.pending.shift()(boxes); },
  };
  Object.defineProperty(document, 'fullscreenEnabled', {value: false});
  navigator.mediaDevices.getUserMedia = async constraints => {
    if (constraints.audio !== false) throw Error('Unexpected audio request');
    const canvas = document.createElement('canvas');
    canvas.width = image?.naturalWidth || 640;
    canvas.height = image?.naturalHeight || 480;
    const context = canvas.getContext('2d');
    const stream = canvas.captureStream(15);
    const [track] = stream.getVideoTracks();
    replay.tracks.push(track);
    function draw() {
      if (image) context.drawImage(image,0,0);
      else {
        context.fillStyle = '#344560';
        context.fillRect(0,0,canvas.width,canvas.height);
        context.fillStyle = replay.pixels;
        context.fillRect(0,0,15,15);
      }
    }
    draw();
    const timer = setInterval(() => {
      if (track.readyState === 'ended') clearInterval(timer);
      else draw();
    },60);
    return stream;
  };
  if (!simulated) return;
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
    {"score": .82, "quad": [[.16,.20],[.33,.20],[.33,.50],[.16,.50]], "corner_visibility": [1,1,0,1]},
    {"score": .70, "quad": [[.58,.19],[.75,.19],[.75,.49],[.58,.49]]},
    {"score": .45, "quad": [[.59,.58],[.76,.58],[.76,.85],[.59,.85]]},
]


def tap_quad(page, quad):
    x, y = [sum(point[i] for point in quad)/4 for i in (0, 1)]
    area = page.locator("#camera-outlines").bounding_box()
    scale = min(area["width"]/640, area["height"]/480)
    page.touchscreen.tap(area["x"] + (area["width"]-640*scale)/2 + x*640*scale,
                         area["y"] + (area["height"]-480*scale)/2 + y*480*scale)


def wait_for_scan(page, count):
    page.wait_for_function("n => approvalReplay.calls.length >= n", arg=count, timeout=12000)


def simulated_approval(browser, url):
    page = browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**", lambda route: route.abort())
    page.goto(url + "/index.html")
    page.evaluate(CAMERA, {"photo":None,"simulated":True})
    page.get_by_role("button",name="Scan board",exact=True).tap()
    view = page.locator("#camera-view")
    picker = page.locator("#outline-detector")
    assert set(picker.locator("option").evaluate_all("nodes => nodes.map(node => node.value)")) == {
        "sleeve-edges", "edge-widest", "edge-overlap",
    }
    expect(view).to_be_visible()
    assert view.bounding_box()["width"] >= 389
    assert view.bounding_box()["height"] >= 843
    wait_for_scan(page,1)
    assert page.evaluate("approvalReplay.calls[0]") == {"mode":"edge-widest","cutoff":.04,"size":[640,480]}

    status = page.locator("#outline-scan-status")
    capture = page.locator("#outline-capture")
    cutoff = page.locator("#outline-cutoff")
    page.evaluate("boxes => approvalReplay.resolve(boxes)",OUTLINES)
    expect(status).to_have_text("2 outlines shown")
    wait_for_scan(page,2)
    page.locator("#outline-clear").tap()
    expect(capture).to_be_disabled()
    page.evaluate("boxes => approvalReplay.resolve(boxes)",OUTLINES)
    wait_for_scan(page,3)
    expect(capture).to_be_disabled()
    picker.select_option("sleeve-edges")
    page.evaluate("boxes => approvalReplay.resolve(boxes)",OUTLINES)
    wait_for_scan(page,4)
    assert page.evaluate("approvalReplay.calls.at(-1).mode") == "sleeve-edges"
    page.evaluate("""() => dispatchEvent(new KeyboardEvent('keydown',
      {key:'AudioVolumeUp',bubbles:true,cancelable:true}))""")
    assert cutoff.input_value() == "65"
    page.evaluate("""() => dispatchEvent(new KeyboardEvent('keydown',
      {key:'AudioVolumeDown',bubbles:true,cancelable:true}))""")
    assert cutoff.input_value() == "60"
    page.evaluate("boxes => approvalReplay.resolve(boxes)",OUTLINES)
    expect(status).to_have_text("2 outlines shown")
    wait_for_scan(page,5)
    capture.tap()
    expect(status).to_contain_text("2 outlines selected")
    page.locator("#outline-retake").tap()
    expect(capture).to_be_disabled()
    page.evaluate("boxes => approvalReplay.resolve(boxes)",OUTLINES)
    wait_for_scan(page,6)
    expect(capture).to_be_disabled()
    page.evaluate("boxes => approvalReplay.resolve(boxes)",OUTLINES)
    expect(status).to_have_text("2 outlines shown")
    wait_for_scan(page,7)
    page.evaluate("approvalReplay.pixels = '#543ddb'")
    capture.tap()
    expect(status).to_contain_text("2 outlines selected")
    page.evaluate("boxes => approvalReplay.resolve(boxes)",OUTLINES[2:])
    tap_quad(page,OUTLINES[1]["quad"])
    expect(status).to_contain_text("1 outline selected")
    page.locator("#outline-undo").tap()
    expect(status).to_contain_text("2 outlines selected")
    tap_quad(page,OUTLINES[1]["quad"])
    assert page.evaluate("approvalReplay.reads.length") == 0
    page.locator("#outline-identify").tap()
    expect(view).to_be_hidden()
    expect(page.locator("#cards")).to_have_value("Sol Ring")
    result = page.evaluate("approvalReplay.reads")
    assert len(result) == 1, result
    pixel = result[0].pop("pixel")
    assert all(abs(a-b) <= 4 for a,b in zip(pixel,[219,117,40,255],strict=True)), pixel
    assert result == [{"quad":OUTLINES[0]["quad"],"size":[640,480],"manual":True,
                       "partial":None,"visibility":[1,1,0,1]}], result
    assert page.evaluate("approvalReplay.staleDetections") == 0
    assert page.evaluate("approvalReplay.tracks.every(track => track.readyState === 'ended')")
    assert not errors, errors
    page.close()


def real_reader(browser, url, photo):
    page = browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    page.route("https://**", lambda route: route.abort())
    page.goto(url + "/index.html")
    page.evaluate(CAMERA, {"photo":photo_url(photo),"simulated":False})
    page.get_by_role("button",name="Scan board",exact=True).tap()
    page.locator("#outline-detector").select_option("sleeve-edges")
    capture = page.locator("#outline-capture")
    expect(capture).to_be_enabled(timeout=20000)
    capture.tap()
    page.locator("#outline-identify").tap()
    expect(page.locator("#cards")).to_have_value("Sol Ring",timeout=40000)
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader-photo",type=Path,help="Board photo with one Sol Ring for a real ID replay")
    args = parser.parse_args()
    with serve({}) as url, sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge",args=["--disable-gpu","--renderer-process-limit=1"])
        try:
            simulated_approval(browser,url)
            print("Full-viewport camera, cutoff, Clear, frozen approval, and exact-crop handoff verified.",flush=True)
            if args.reader_photo:
                real_reader(browser,url,args.reader_photo)
                print("The existing card reader identified Sol Ring from an approved camera outline.",flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
