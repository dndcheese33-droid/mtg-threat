"""Exercise the phone preview with a real video element and controlled scans."""

import argparse
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from benchmark_board_quads import photo_url, serve


MOCK_CAMERA = """async ({photo}) => {
  const image = photo ? new Image() : null;
  if (image) {
    image.src = photo;
    await image.decode();
  }
  const replay = window.liveReplay = {
    calls: [], tracks: [], cameraRequests: [], pending: [], active: 0, peak: 0,
    size: image ? [image.naturalWidth,image.naturalHeight] : [640,480],
    empty: false, fallbackCalls: 0, workerModes: [],
    finish(boxes) {
      const resolve = this.pending.shift();
      if (!resolve) throw Error('No frame is waiting');
      resolve(boxes);
    },
  };
  navigator.mediaDevices.getUserMedia = async constraints => {
    replay.cameraRequests.push(constraints);
    const canvas = document.createElement('canvas');
    [canvas.width,canvas.height] = replay.size;
    const context = canvas.getContext('2d');
    const stream = canvas.captureStream(15);
    const [track] = stream.getVideoTracks();
    replay.tracks.push(track);
    function draw() {
      if (image) {
        context.drawImage(image,0,0);
        return;
      }
      context.fillStyle = '#254864';
      context.fillRect(0,0,canvas.width,canvas.height);
      context.fillStyle = '#f5a23e';
      context.fillRect(0,0,canvas.width/4,canvas.height/3);
    }
    draw();
    const timer = setInterval(() => {
      if (track.readyState === 'ended') clearInterval(timer);
      else draw();
    }, 60);
    return stream;
  };
  if (image) {
    const detect = window.blackBoardDetect;
    window.blackBoardDetect = (...args) => {
      replay.fallbackCalls++;
      return detect(...args);
    };
    const createWorker = window.createBoardScanWorker;
    window.createBoardScanWorker = (...args) => {
      const worker = createWorker(...args);
      if (!worker) return worker;
      const scan = worker.detect.bind(worker);
      worker.detect = async (frame,mode) => {
        const boxes = await scan(frame,mode);
        replay.workerModes.push(mode);
        return boxes;
      };
      return worker;
    };
    return;
  }
  window.createBoardScanWorker = () => null;
  window.blackBoardDetect = async (frame,options) => {
    replay.active++;
    replay.peak = Math.max(replay.active,replay.peak);
    const [r,g,b] = frame.getContext('2d').getImageData(4,4,1,1).data;
    replay.calls.push({
      mode: options.mode, cutoff: options.cutoff, size: [frame.width,frame.height],
      hasVideoPixels: r > g && g > b,
    });
    try {
      return replay.empty ? [] : await new Promise(resolve => replay.pending.push(resolve));
    } finally {
      replay.active--;
    }
  };
}"""


CARDS = [
    {"score": .83, "quad": [[.12,.18],[.31,.18],[.31,.49],[.12,.49]]},
    {"score": .47, "quad": [[.50,.24],[.72,.24],[.72,.57],[.50,.57]]},
]


def wait_for_call(page, count):
    page.wait_for_function("n => liveReplay.calls.length >= n", arg=count, timeout=10000)


def ink_at_cards(canvas):
    return canvas.evaluate("""(canvas,points) => {
      const context = canvas.getContext('2d');
      return points.map(([x,y]) => context.getImageData(
        Math.round(x*canvas.width),Math.round(y*canvas.height),1,1
      ).data[3] > 0);
    }""", [card["quad"][0] for card in CARDS])


def assert_video_alignment(page, ratio):
    geometry = page.evaluate("""() => {
      const video = document.querySelector('#live-video');
      const canvas = document.querySelector('#board-view');
      const a = video.getBoundingClientRect(), b = canvas.getBoundingClientRect();
      return {
        video: video.videoWidth/video.videoHeight,
        canvas: canvas.width/canvas.height,
        offsets: ['left','top','width','height'].map(key => Math.abs(a[key]-b[key])),
        playback: video.muted && video.playsInline && !video.paused,
      };
    }""")
    assert geometry["playback"], geometry
    assert abs(geometry["video"] - ratio) < .01, geometry
    assert abs(geometry["canvas"] - ratio) < .01, geometry
    assert max(geometry["offsets"]) < 2, geometry


def replay_camera(browser, url):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    errors, uploads = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: uploads.append(request.url) if request.method != "GET" else None)
    page.route("https://**", lambda route: route.abort())
    page.goto(url + "/black-corners.html")
    page.evaluate(MOCK_CAMERA, {"photo": None})

    picker = page.locator("#detector-mode")
    assert picker.locator("option").evaluate_all("options => options.map(option => option.value)") == [
        "sleeve-edges", "edge-widest", "edge-overlap",
    ]
    picker.select_option("edge-widest")
    start, stop = page.locator("#start-camera"), page.locator("#stop-camera")
    canvas, slider = page.locator("#board-view"), page.locator("#confidence-cutoff")
    start.tap()
    wait_for_call(page, 1)
    assert_video_alignment(page, 4/3)
    requests = page.evaluate("liveReplay.cameraRequests")
    assert len(requests) == 1 and not requests[0].get("audio"), requests
    first = page.evaluate("liveReplay.calls[0]")
    assert first["mode"] == "edge-widest" and first["cutoff"] == .04 and first["hasVideoPixels"], first

    # Block the first scan past an entire scheduling interval to check backpressure.
    page.wait_for_timeout(820)
    assert page.evaluate("liveReplay.calls.length") == 1
    slider.fill("60")
    page.evaluate("boxes => liveReplay.finish(boxes)", CARDS)
    expect(canvas).to_have_attribute("aria-label", "Live board with 1 card outline")
    assert ink_at_cards(canvas) == [True, False]
    wait_for_call(page, 2)
    slider.fill("90")
    expect(canvas).to_have_attribute("aria-label", "Live board")
    assert ink_at_cards(canvas) == [False, False]
    slider.fill("44")
    expect(canvas).to_have_attribute("aria-label", "Live board with 2 card outlines")
    assert ink_at_cards(canvas) == [True, True]
    assert page.evaluate("liveReplay.calls.length") == 2

    page.locator("#confidence-increase").tap()
    assert slider.input_value() == "49"
    expect(canvas).to_have_attribute("aria-label", "Live board with 1 card outline")
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("-")
    assert slider.input_value() == "44"
    page.evaluate("""window.dispatchEvent(new KeyboardEvent('keydown',
      {key:'AudioVolumeUp',code:'AudioVolumeUp',bubbles:true,cancelable:true}))""")
    assert slider.input_value() == "49"
    page.locator("#confidence-decrease").tap()
    expect(canvas).to_have_attribute("aria-label", "Live board with 2 card outlines")

    # An old result must stay cleared after switching modes while a scan is busy.
    picker.select_option("edge-overlap")
    expect(canvas).to_have_attribute("aria-label", "Live board")
    page.evaluate("boxes => liveReplay.finish(boxes)", CARDS)
    wait_for_call(page, 3)
    assert page.evaluate("liveReplay.calls.map(call => call.mode)") == [
        "edge-widest", "edge-widest", "edge-overlap",
    ]
    expect(canvas).to_have_attribute("aria-label", "Live board")
    slider.fill("60")
    page.evaluate("boxes => { liveReplay.empty = true; liveReplay.finish(boxes); }", CARDS[:1])
    expect(canvas).to_have_attribute("aria-label", "Live board with 1 card outline")
    wait_for_call(page, 4)
    expect(canvas).to_have_attribute("aria-label", "Live board with 1 card outline")
    expect(canvas).to_have_attribute("aria-label", "Live board", timeout=9000)
    assert page.evaluate("liveReplay.peak") == 1

    stop.tap()
    page.wait_for_function("liveReplay.tracks[0].readyState === 'ended'")
    expect(start).to_be_visible()
    expect(page.locator("#live-video")).to_be_hidden()
    call_count = page.evaluate("liveReplay.calls.length")
    page.wait_for_timeout(820)
    assert page.evaluate("liveReplay.calls.length") == call_count

    # Restart with a portrait stream to exercise the other camera aspect.
    page.evaluate("liveReplay.size = [480,640]")
    start.tap()
    wait_for_call(page, call_count + 1)
    assert_video_alignment(page, 3/4)
    stop.tap()
    page.wait_for_function("liveReplay.tracks.every(track => track.readyState === 'ended')")
    assert not errors, errors
    assert not uploads, uploads
    page.close()


def replay_worker(browser, url, image):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    workers = []
    page.on("worker", lambda worker: workers.append(worker.url))
    page.goto(url + "/black-corners.html")
    page.evaluate(MOCK_CAMERA, {"photo": photo_url(image)})
    picker = page.locator("#detector-mode")
    canvas, slider = page.locator("#board-view"), page.locator("#confidence-cutoff")
    picker.select_option("sleeve-edges")
    page.locator("#start-camera").tap()
    for mode in ("sleeve-edges", "edge-widest", "edge-overlap"):
        if mode != picker.input_value():
            picker.select_option(mode)
        slider.fill("4")
        page.wait_for_function("mode => liveReplay.workerModes.includes(mode)", arg=mode, timeout=25000)
        expect(canvas).to_have_attribute("aria-label", re.compile(r"^Live board with [1-9]\d* card outlines?$"),
                                         timeout=25000)
    page.locator("#stop-camera").tap()
    page.wait_for_function("liveReplay.tracks.every(track => track.readyState === 'ended')")
    assert any(url.endswith("/black-corners-worker.js") for url in workers), workers
    assert page.evaluate("liveReplay.fallbackCalls") == 0
    page.close()
    print("All three detectors ran on camera frames in the production worker.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-photo", type=Path, help="Replay a known board through the production worker")
    args = parser.parse_args()
    with serve({}) as url, sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", args=["--disable-gpu", "--renderer-process-limit=1"])
        try:
            replay_camera(browser, url)
            print("Live camera scheduling, cutoff, outline expiry, and stream cleanup verified.", flush=True)
            if args.worker_photo:
                replay_worker(browser, url, args.worker_photo)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
