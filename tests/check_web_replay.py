"""Run the browser UI on a still fixture supplied by a canvas stream."""
import argparse
import base64
import json
from math import hypot, isclose
import re
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright
from test_web_assets import BFZ_MOUNTAIN_268

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
parser.add_argument("--mass-scan-only", action="store_true", help="Stop after the camera capture and burst checks.")
args = parser.parse_args()
entries = json.loads((root / "src/recognition/card_hashes.json").read_text(encoding="utf-8"))
fixture = root / ".cache/iteration-replay.jpg"
fixture.parent.mkdir(exist_ok=True)
board = Image.new("RGB", (1050, 650), "#cfba9c")
for x, name in [(75, "Sol Ring"), (550, "Command Tower")]:
    candidates = sorted(row["scryfall_id"] for row in entries if row["name"] == name)
    path = next(root / "data/card-images" / (item + ".jpg") for item in candidates
                if (root / "data/card-images" / (item + ".jpg")).exists())
    with Image.open(path) as image:
        board.paste(image.resize((325, 450)), (x, 100))
board.save(fixture)

with sync_playwright() as p:
    edge = p.chromium.launch(executable_path=args.edge)
    page=edge.new_page(viewport={"width":390,"height":844})
    page.on("pageerror", lambda error: print("PAGE",error,flush=True))
    page.goto((root/"web/index.html").as_uri())
    page.get_by_text("Other scan tools", exact=True).click()
    page.locator("#upload").set_input_files(fixture)
    page.wait_for_function("document.querySelector('#frozen').width === 1050")
    page.wait_for_function("!document.querySelector('#camera').disabled")
    assert page.locator("#reviewed-list li").count() == 2
    assert set(page.locator("#cards").input_value().splitlines()) == {"Sol Ring", "Command Tower"}
    for degrees, transpose in [(90, Image.Transpose.ROTATE_90), (270, Image.Transpose.ROTATE_270)]:
        sideways = root / f".cache/iteration-replay-{degrees}.jpg"
        board.transpose(transpose).save(sideways)
        page.locator("#upload").set_input_files(sideways)
        page.wait_for_function("!document.querySelector('#camera').disabled", timeout=45000)
        assert page.locator("#frozen").evaluate("canvas => [canvas.width, canvas.height]") == list(board.size)
        assert set(page.locator("#cards").input_value().splitlines()) == {"Sol Ring", "Command Tower"}
    replay=page.evaluate("""async source => {
        const c = new Image();
        c.src = source;
        await c.decode();
        const tc = document.createElement('canvas');
        tc.width = c.width; tc.height = c.height;
        const ctx = tc.getContext('2d');
        ctx.drawImage(c,0,0);
        const snapshot=ctx.getImageData(0,0,tc.width,tc.height);
        navigator.mediaDevices.getUserMedia = async () => {
          const capture = window.replayCloseup ? document.createElement('canvas') : tc;
          const [offsetX, offsetY] = window.replayCloseup ? [-75, -100] : [0, 0];
          if (window.replayCloseup) {
            capture.width = 325;
            capture.height = 450;
          }
          const captureContext = capture.getContext('2d');
          captureContext.putImageData(snapshot, offsetX, offsetY);
          const stream=capture.captureStream(10);
          const [track] = stream.getVideoTracks();
          window.replayTrack = track;
          let tick = 0;
          const refresh = setInterval(() => {
            if (track.readyState === 'ended') {
              clearInterval(refresh);
              return;
            }
            captureContext.putImageData(snapshot, offsetX, offsetY);
            const shade = 4 * (++tick % 64);
            if (!window.replayCloseup) {
              captureContext.fillStyle = `rgb(${shade}, ${shade}, ${shade})`;
              captureContext.fillRect(capture.width / 2 - 8, capture.height / 2 - 8, 16, 16);
            }
          }, 100);
          return stream;
        };
        const detected=await detectCardBoxes(tc);
        return {boxes:detected.length, names:await Promise.all(detected.map(box=>recognizeCardBox(tc,box,window.MTG_CARD_CATALOG,false)))};
    }""", "data:image/jpeg;base64," + base64.b64encode(fixture.read_bytes()).decode("ascii"))
    assert replay["boxes"] == 2
    assert {result["name"] for result in replay["names"]} == {"Sol Ring", "Command Tower"}, replay
    print("artwork",[(entry["name"],entry["candidates"][0]) for entry in replay["names"]],flush=True)
    start_camera = page.get_by_role("button", name="Mass Scan", exact=True)
    camera = page.get_by_role("dialog", name="Live camera", exact=True)
    take_photo = camera.get_by_role("button", name="Take photo", exact=True)
    page.evaluate("""() => {
      Object.defineProperty(document, 'fullscreenEnabled', {value: false, configurable: true});
      Object.defineProperty(screen.orientation, 'angle', {value: undefined, configurable: true});
      const detect = window.detectCardBoxes;
      const first = [.39, .20, .10, .25];
      const second = [.52, .56, .10, .23];
      second.quad = [[.52, .56], [.62, .58], [.61, .79], [.53, .78]];
      window.detectCardBoxes = (frame, options) => options
        ? (window.clearReplayOutlines ? [] : [first, second]) : detect(frame);
      window.restoreReplayDetector = () => { window.detectCardBoxes = detect; };
    }""")
    start_camera.click()
    page.wait_for_function("!document.querySelector('#shutter').disabled")
    assert camera.get_by_role("radio", name="Mass Scan", exact=True).is_checked()
    assert camera.get_by_role("radio", name="Chain Scan", exact=True).is_hidden()
    portrait = page.viewport_size
    landscape = {"width": portrait["height"], "height": portrait["width"]}
    for view in [portrait, landscape]:
        page.set_viewport_size(view)
        page.wait_for_function("""({width, height}) => {
          const camera = document.querySelector('#camera-view').getBoundingClientRect();
          return camera.width === width && camera.height === height;
        }""", arg=view)
        for surface in [camera, page.locator("#video")]:
            assert surface.bounding_box() == {"x": 0, "y": 0, **view}
        page.wait_for_function("""({width, height}) => {
          const video = document.querySelector('#video');
          const layer = document.querySelector('#camera-outlines');
          if (layer.width !== width || layer.height !== height) return false;
          const scale = Math.max(width / video.videoWidth, height / video.videoHeight);
          const projectedWidth = scale * video.videoWidth;
          const projectedHeight = scale * video.videoHeight;
          const context = layer.getContext('2d', {willReadFrequently: true});
          const alpha = (u, v) => context.getImageData(
            Math.floor((width - projectedWidth) / 2 + u * projectedWidth),
            Math.floor((height - projectedHeight) / 2 + v * projectedHeight), 1, 1).data[3];
          return alpha(.44, .20) && alpha(.57, .57) && !alpha(.44, .30) && !alpha(.57, .65);
        }""", arg=view)
        shutter_box = take_photo.bounding_box()
        modes_box = camera.get_by_role("group", name="Camera mode", exact=True).bounding_box()
        assert shutter_box["x"] + shutter_box["width"] / 2 == view["width"] / 2
        assert view["height"] - shutter_box["y"] - shutter_box["height"] == 12
        assert (modes_box["y"] < shutter_box["y"]) == (view is portrait)

    for modern, legacy, edge_name in [(90, None, "right"), (270, None, "left"),
                                     (90, -90, "left"), (None, 90, "right")]:
        page.evaluate("""([modern, legacy]) => {
          Object.defineProperty(screen.orientation, 'angle', {value: modern ?? undefined, configurable: true});
          Object.defineProperty(window, 'orientation', {value: legacy ?? undefined, configurable: true});
          if (legacy === null) screen.orientation.dispatchEvent(new Event('change'));
          else window.dispatchEvent(new Event('orientationchange'));
        }""", [modern, legacy])
        shutter_box = take_photo.bounding_box()
        assert shutter_box["y"] + shutter_box["height"] / 2 == landscape["height"] / 2
        if edge_name == "left":
            assert shutter_box["x"] == 12
        else:
            assert landscape["width"] - shutter_box["x"] - shutter_box["width"] == 12
        modes_box = camera.get_by_role("group", name="Camera mode", exact=True).bounding_box()
        assert landscape["height"] - modes_box["y"] - modes_box["height"] == 12
        assert page.evaluate("""({x, y, width, height}) =>
          document.elementFromPoint(x + width / 2, y + height / 2).id === 'shutter'""", shutter_box)

    page.set_viewport_size(portrait)
    page.evaluate("""() => {
      Object.defineProperty(screen.orientation, 'angle', {value: 180, configurable: true});
      delete window.orientation;
      screen.orientation.dispatchEvent(new Event('change'));
    }""")
    page.wait_for_function("document.querySelector('#camera-view').clientHeight === 844")
    assert take_photo.bounding_box()["y"] == 12
    page.evaluate("""() => {
      delete screen.orientation.angle;
      screen.orientation.dispatchEvent(new Event('change'));
      window.clearReplayOutlines = true;
    }""")
    page.wait_for_function("document.querySelector('#camera-outlines').width === 0")
    assert camera.get_by_role("radio", name="Mass Scan", exact=True).is_checked()
    camera.get_by_role("button", name="Close camera", exact=True).click()
    camera.wait_for(state="hidden")
    page.wait_for_function("window.replayTrack?.readyState === 'ended'")
    assert set(page.locator("#cards").input_value().splitlines()) == {"Sol Ring", "Command Tower"}
    page.evaluate("""() => {
      delete document.fullscreenEnabled;
      window.restoreReplayDetector();
    }""")

    page.evaluate("""() => {
      const detect = window.detectBoardPhotoBoxes;
      window.photoDetections = 0;
      window.detectBoardPhotoBoxes = (image, options) => {
        window.photoDetections++;
        return detect(image, options);
      };
    }""")
    start_camera.click()
    page.wait_for_function("document.fullscreenElement === document.querySelector('#camera-surface')")
    page.wait_for_function("document.querySelector('#camera-outlines').width > 0")
    take_photo.click()
    camera.wait_for(state="hidden")
    page.wait_for_function("document.fullscreenElement === null")
    page.wait_for_function("window.replayTrack?.readyState === 'ended'")
    assert page.evaluate("document.querySelector('#camera-outlines').width") == 0
    page.wait_for_function("window.photoDetections > 0")
    page.wait_for_function("document.querySelectorAll('#reviewed-list li').length === 2", timeout=45000)
    assert set(page.locator("#cards").input_value().splitlines()) == {"Sol Ring", "Command Tower"}
    print("capture:",page.locator("#status").inner_text(),flush=True)

    start_autoscan = camera.get_by_role("button", name="Start Auto Mass Scan", exact=True)
    start_camera.click()
    camera.get_by_text("Auto Mass Scan", exact=True).click()
    assert camera.get_by_role("radio", name="Auto Mass Scan", exact=True).is_checked()
    start_autoscan.click()
    camera.wait_for(state="hidden")
    page.wait_for_function("!document.querySelector('#camera').disabled", timeout=45000)
    captured = page.locator("#cards").input_value().splitlines()
    assert set(captured) == {"Sol Ring", "Command Tower"}, captured
    assert page.locator("#reviewed-list li").count() == 2
    print("autoscan:", page.locator("#status").inner_text(), flush=True)

    page.evaluate("""() => {
      window.replayCloseup = true;
      window.detectCardBoxes = async () => [];
    }""")
    start_camera.click()
    camera.get_by_text("Auto Mass Scan", exact=True).click()
    start_autoscan.click()
    camera.wait_for(state="hidden")
    page.wait_for_function("!document.querySelector('#camera').disabled", timeout=45000)
    assert page.locator("#cards").input_value().splitlines() == ["Sol Ring"]
    assert page.locator("#reviewed-list li").count() == 1
    page.evaluate("window.replayCloseup = false")

    page.evaluate("""() => {
      const marker = image => image.getContext('2d').getImageData(image.width / 2, image.height / 2, 1, 1).data[0];
      window.burstSamples = [];
      window.burstReview = [];
      window.previewProbes = 0;
      window.detectCardBoxes = async (_, options) => {
        if (!document.querySelector('#mode-autoscan').checked) return [];
        window.previewProbes++;
        await new Promise(resolve => { window.releasePreviewProbe = resolve; });
        window.previewProbeCancelled = !options.current();
        return [[.39, .20, .10, .25]];
      };
      window.detectBoardPhotoBoxes = async image => {
        if (!window.burstSamples.length) {
          window.burstDetectionStartedInCamera = document.querySelector('#camera-view').open;
          await new Promise(resolve => setTimeout(resolve, 2200));
        }
        const index = window.burstSamples.length;
        const cuts = index === 1 ? [[.08, .12, .26, .70], [.54, .12, .26, .70]] :
          index === 0 || index === 2 ? [[.39, .12, .12, .70]] : [[.72, .12, .24, .70]];
        for (const box of cuts) box.sample = index;
        window.burstSamples.push({count: cuts.length, marker: marker(image)});
        return cuts;
      };
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async (image, box) => {
        window.burstReview.push({sample: box.sample, marker: marker(image)});
        const name = box[0] < .3 ? 'Arcane Signet' : box[0] < .5 ? 'Command Tower' :
          box[0] < .7 ? 'Command Tower' : 'Deadeye Navigator';
        return {name: box[0] === .39 ? '' : name, candidates: [{name, score: box[0] === .39 ? .79 : .95}]};
      };
    }""")
    start_camera.click()
    camera.get_by_text("Auto Mass Scan", exact=True).click()
    page.wait_for_function("window.previewProbes === 1")
    start_autoscan.click()
    assert camera.get_by_role("status").inner_text() == "Scanning for 5 seconds…"
    page.evaluate("window.releasePreviewProbe()")
    page.wait_for_function("window.previewProbeCancelled === true")
    assert page.evaluate("document.querySelector('#camera-outlines').width") == 0
    camera.wait_for(state="hidden")
    page.wait_for_function("window.replayTrack?.readyState === 'ended'")
    page.get_by_role("button", name="Edit Arcane Signet", exact=True).wait_for(timeout=45000)
    assert sorted(page.locator("#cards").input_value().splitlines()) == ["Arcane Signet", "Command Tower", "Deadeye Navigator"]
    assert page.locator("#pending-scan-list li").count() == 0
    page.get_by_role("button", name="Edit Deadeye Navigator", exact=True).click()
    page.get_by_role("heading", name="Edit Deadeye Navigator", exact=True).wait_for()
    samples, reviewed_markers = page.evaluate("[window.burstSamples, window.burstReview]")
    assert not page.evaluate("window.burstDetectionStartedInCamera")
    assert page.evaluate("window.previewProbes") == 1
    assert 4 <= len(samples) <= 8, samples
    assert [sample["count"] for sample in samples] == [1, 2, *([1] * (len(samples) - 2))], samples
    assert len({sample["marker"] for sample in samples}) >= 2, samples
    assert reviewed_markers == [
        {"sample": index, "marker": sample["marker"]}
        for index, sample in enumerate(samples) for _ in range(sample["count"])
    ], (samples, reviewed_markers)
    if args.mass_scan_only:
        edge.close()
        print("Mass Scan replay passed.", flush=True)
        raise SystemExit(0)
    for cards, words in [
      ("Null Rod", ["Stax score: 4/10"]),
      ("Null Rod\nMycosynth Lattice", ["Stax score: 10/10", "makes lands artifacts"]),
      ("Karn, the Great Creator\nMycosynth Lattice", ["Stax score: 10/10", "1 complete lock combos"]),
      ("Urza, Lord High Artificer\nDeadeye Navigator\nSol Ring\nArcane Signet", ["Deadeye Navigator can blink Urza","2 artifact","Value/Synergy"]),
      ("Unwinding Clock\nSol Ring\nArcane Signet", ["Unwinding Clock can support Sol Ring","Unwinding Clock can support Arcane Signet"]),
      ("Urza, Lord High Artificer\n3 × Sol Ring", ["Cards: 4", "3 artifact"]),
    ]:
        page.locator("#cards").fill(cards)
        page.locator("#analyze").click()
        for word in words:
            page.wait_for_function("(text) => document.querySelector('#results').textContent.includes(text)",arg=word,timeout=35000)
        print(page.locator("#results").inner_text().split("Value/Synergy:")[-1][:400],flush=True)
    closeup = edge.new_page()
    page.locator("#cards").fill("Karn, the Great Creator")
    page.locator("#analyze").click()
    missing_lattice = page.locator('#combo-details a[href$="/combo/3263-5089/"]')
    assert missing_lattice.inner_text(timeout=35000) == "Mycosynth Lattice"
    page.close()
    closeup.goto((root / "web/index.html").as_uri())
    command_tower = min(root / "data/card-images" / (row["scryfall_id"] + ".jpg")
                        for row in entries if row["name"] == "Command Tower"
                        and (root / "data/card-images" / (row["scryfall_id"] + ".jpg")).exists())
    closeup.locator("#upload").set_input_files(command_tower)
    closeup.wait_for_function("!document.querySelector('#camera').disabled", timeout=45000)
    if not closeup.get_by_role("button", name="Edit Command Tower", exact=True).count():
        closeup.get_by_role("button", name="Command Tower", exact=True).click(timeout=20000)
    assert closeup.locator("#cards").input_value() == "Command Tower"
    closeup.close()

    saved_board = root / ".cache/live_scan/nexigo_highres.png"
    if saved_board.is_file():
        real = edge.new_page()
        # Test the exact reference match even when the OCR CDN is unavailable.
        real.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
            window.scanCardTitle = async () => [];
        });""")
        real.goto((root / "web/index.html").as_uri())
        real.route("https://cards.scryfall.io/**", lambda route: route.fulfill(path=fixture))
        real.locator("#upload").set_input_files(saved_board)
        real.locator("#suggestions h3").wait_for(timeout=80000)
        assert "cards found" in real.locator("#status").inner_text()
        mountain = real.get_by_role("button", name="Edit Mountain", exact=True)
        mountain.wait_for()
        for _ in range(20):
            if real.get_by_role("button", name="Edit Magda, Brazen Outlaw").count():
                break
            option = real.get_by_role("button", name="Magda, Brazen Outlaw", exact=True)
            if option.count():
                option.click()
                break
            skip = real.get_by_role("button", name="Not a card", exact=True)
            if not skip.count():
                break
            skip.click()
        assert "Magda, Brazen Outlaw" in real.locator("#reviewed-list").inner_text()
        mountain.click()
        mountain_preview = real.get_by_role("button", name="Mountain", exact=True).locator("img")
        assert BFZ_MOUNTAIN_268 in mountain_preview.get_attribute("src")
        real.close()

    # A second upload made during a scan must discard the first result.
    upload_page = edge.new_page()
    upload_page.goto((root / "web/index.html").as_uri())
    upload_page.evaluate("""() => {
      window.started = 0;
      window.matchCard = async () => {
        const request = ++window.started;
        await new Promise(resolve => setTimeout(resolve, 300));
        const name = request === 1 ? 'Sol Ring' : 'Command Tower';
        return {name, candidates: [{name, score: .95}]};
      };
    }""")
    uploads = []
    for i in range(2):
        file = fixture.parent / f"ocr-replay-{i}.png"
        Image.new("RGB", (200, 280), "white").save(file)
        uploads.append(file)
    upload_page.locator("#upload").set_input_files(uploads[0])
    upload_page.wait_for_function("window.started === 1")
    upload_page.locator("#upload").set_input_files(uploads[1])
    upload_page.get_by_role("button", name="Edit Command Tower", exact=True).wait_for(timeout=15000)
    assert upload_page.locator("#cards").input_value() == "Command Tower"
    upload_page.close()
    guess_page = edge.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    guess_page.goto((root / "web/index.html").as_uri())
    guess_page.evaluate("() => { window.detectBoardPhotoBoxes = (...args) => window.detectCardBoxes(...args); }")
    guess_page.route("https://cards.scryfall.io/**", lambda route: route.fulfill(path=fixture))
    sol_ring_url = guess_page.evaluate("'https://cards.scryfall.io/normal/' + MTG_CARD_PREVIEWS['Sol Ring']")
    delayed_art = []
    guess_page.route(sol_ring_url, lambda route: delayed_art.append(route), times=1)
    guess_page.evaluate("""() => {
      const valid = [.1,.1,.26,.5];
      valid.quad = [[.16,.1],[.36,.17],[.31,.6],[.10,.54]];
      window.detectCardBoxes = async () => [valid, [.5,.1,.2,.5]];
      window.recognizeCardBox = async (_, box) => box[0] < .3
        ? {name:'', candidates:[{name:'Sol Ring',score:.72},{name:'Arcane Signet',score:.69}]}
        : {name:'', candidates:[{name:'Command Tower',score:.70}]};
      window.matchCard = async (image, catalog, ocr) => {
        window.rematched.push([image.width, image.height, ocr]);
        return image.width > image.height
          ? {name:'', candidates:[{name:'Arcane Signet',score:.74}]}
          : {name:'', candidates:[{name:'Sol Ring',score:.72},{name:'Arcane Signet',score:.69}]};
      };
      const fillText = CanvasRenderingContext2D.prototype.fillText;
      window.rematched = [];
      window.scanLabels = [];
      CanvasRenderingContext2D.prototype.fillText = function(label, ...args) {
        if (this.canvas.id === 'frozen') {
          const {a, b, e, f} = this.getTransform();
          window.scanLabels.push({label, transform: [a, b, e, f]});
        }
        return fillText.call(this, label, ...args);
      };
    }""")
    with guess_page.expect_request(sol_ring_url):
        guess_page.locator("#upload").set_input_files(fixture)
    guess_page.get_by_role("heading", name="Best guess: Sol Ring").wait_for()
    pending_guess = guess_page.get_by_role("button", name="Sol Ring", exact=True)
    pending_guess.locator(".guess-name").wait_for()
    assert pending_guess.is_enabled()
    assert pending_guess.locator(".guess-name").evaluate("tile => getComputedStyle(tile).backgroundColor") != "rgba(0, 0, 0, 0)"
    delayed_art[0].fulfill(path=fixture)
    pending_guess.locator("img").wait_for()
    assert pending_guess.locator(".guess-name").is_hidden()

    def click_frozen_region(page, x, y):
        frozen = page.locator("#frozen")
        frozen.scroll_into_view_if_needed()
        frame = frozen.bounding_box()
        width, height = frozen.evaluate("canvas => [canvas.width, canvas.height]")
        scale = min(frame["width"] / width, frame["height"] / height)
        image_width, image_height = width * scale, height * scale
        image_left = frame["x"] + (frame["width"] - image_width) / 2
        image_top = frame["y"] + (frame["height"] - image_height) / 2
        page.mouse.click(image_left + x * image_width, image_top + y * image_height)

    click_frozen_region(guess_page, .6, .35)
    guess_page.get_by_role("heading", name="Best guess: Command Tower").wait_for()
    # This point is inside the first card's bounding rectangle but outside its tilted polygon.
    click_frozen_region(guess_page, .11, .12)
    assert guess_page.get_by_role("heading", name="Best guess: Command Tower").is_visible()
    guess_page.get_by_role("button", name="Review possible Sol Ring from scan", exact=True).press("Enter")
    guess_page.get_by_role("heading", name="Best guess: Sol Ring").wait_for()
    manual_name = guess_page.get_by_role("combobox", name="Enter another card name")
    assert manual_name.count() == 1
    assert guess_page.locator("#suggestions img").count() == 2
    guess_page.locator(".choices button img").first.wait_for()
    assert not guess_page.locator(".choices button span").first.is_visible()
    assert guess_page.locator(".choices button").first.evaluate(
        "button => getComputedStyle(button).backgroundColor") == "rgba(0, 0, 0, 0)"
    crop = guess_page.locator(".captured-card canvas")
    crop.wait_for()
    assert crop.get_attribute("width") == "360"
    assert crop.get_attribute("height") == "504"
    assert all("/normal/" in url for url in guess_page.locator(".choices img").evaluate_all(
        "images => images.map(image => image.src)"))
    assert crop.bounding_box()["x"] < guess_page.locator(".choices").bounding_box()["x"]
    def assert_scan_label(label, edge_start, edge_end):
        actual = guess_page.evaluate("label => window.scanLabels.filter(item => item.label === label).at(-1)?.transform", label)
        x, y = [fraction * extent for fraction, extent in zip(edge_start, board.size)]
        right, bottom = [fraction * extent for fraction, extent in zip(edge_end, board.size)]
        length = hypot(right - x, bottom - y)
        expected = [(right - x) / length, (bottom - y) / length, x, y]
        assert actual and all(isclose(value, target, abs_tol=.01) for value, target in zip(actual, expected)), (label, actual, expected)

    top_left, top_right, bottom_right, bottom_left = (.16, .1), (.36, .17), (.31, .6), (.10, .54)
    assert_scan_label("Best guess: Sol Ring", top_left, top_right)
    original_crop = crop.evaluate("canvas => canvas.toDataURL()")
    rotate = guess_page.get_by_role("button", name="Rotate and rematch", exact=True)
    rotate.click()
    guess_page.get_by_role("heading", name="Best guess: Arcane Signet").wait_for()
    assert crop.get_attribute("width") == "504"
    assert crop.get_attribute("height") == "360"
    assert crop.evaluate("canvas => canvas.toDataURL()") != original_crop
    assert guess_page.locator("#reviewed-list li").count() == 0
    assert_scan_label("Best guess: Arcane Signet", bottom_left, top_left)
    guess_page.evaluate("window.scanLabels.length = 0")
    rotate.click()
    guess_page.get_by_role("heading", name="Best guess: Sol Ring").wait_for()
    assert crop.get_attribute("width") == "360"
    assert crop.get_attribute("height") == "504"
    assert guess_page.evaluate("window.rematched") == [[504, 360, True], [360, 504, True]]
    assert_scan_label("Best guess: Sol Ring", bottom_right, bottom_left)
    assert guess_page.get_by_role("button", name="Use typed name", exact=True).count() == 0
    assert guess_page.get_by_role("button", name="Not a card", exact=True).is_visible()
    manual_name.fill("Arcane Sign")
    search_suggestions = guess_page.get_by_role("listbox", name="Card name suggestions", exact=True)
    assert guess_page.get_by_role("heading", name="Best guess: Sol Ring", exact=True).is_visible()
    assert guess_page.locator("#reviewed-list li").count() == 0
    search_suggestions.get_by_role("option", name="Arcane Signet", exact=True).tap()
    guess_page.get_by_role("heading", name="Best guess: Command Tower").wait_for()
    assert guess_page.get_by_role("button", name="Edit Arcane Signet", exact=True).is_visible()
    assert search_suggestions.is_hidden()
    manual_name.fill("Island")
    assert guess_page.get_by_role("heading", name="Best guess: Command Tower", exact=True).is_visible()
    manual_name.press("Enter")
    assert manual_name.count() == 0
    assert guess_page.locator("#reviewed-list li").count() == 2
    assert guess_page.locator("#cards").input_value().splitlines() == ["Arcane Signet", "Island"]
    signet_box = guess_page.get_by_role("button", name="Open Arcane Signet from scan", exact=True)
    guess_page.set_viewport_size({"width": 700, "height": 270})
    guess_page.evaluate("window.scanLabels.length = 0")
    click_frozen_region(guess_page, .2, .35)
    guess_page.get_by_role("heading", name="Edit Arcane Signet", exact=True).wait_for()
    assert signet_box.get_attribute("aria-current") == "true"
    assert_scan_label("Arcane Signet", bottom_right, bottom_left)
    guess_page.set_viewport_size({"width": 390, "height": 844})
    quantity = guess_page.get_by_label("Quantity", exact=True)
    assert quantity.input_value() == "1"
    quantity.fill("3")
    counter_type = guess_page.get_by_label("Counter type", exact=True)
    counter_count = guess_page.get_by_label("Counter count", exact=True)
    add_counter = guess_page.get_by_role("button", name="Add counter", exact=True)
    for kind, count in [("Energy", "1"), ("Energy", "1"), ("Time", "3"), ("Flying", "1")]:
        counter_type.fill(kind)
        counter_count.fill(count)
        add_counter.click()
    guess_page.get_by_role("button", name="Open Island from scan", exact=True).click()
    guess_page.get_by_role("heading", name="Edit Island", exact=True).wait_for()
    assert quantity.input_value() == "1"
    assert guess_page.get_by_label("Energy counter count", exact=True).count() == 0
    guess_page.get_by_role("button", name="Edit Arcane Signet", exact=True).click()
    guess_page.get_by_role("heading", name="Edit Arcane Signet", exact=True).wait_for()
    assert quantity.input_value() == "3"
    assert guess_page.get_by_label("Energy counter count", exact=True).input_value() == "2"
    assert guess_page.get_by_label("Time counter count", exact=True).input_value() == "3"
    assert guess_page.get_by_label("Flying counter count", exact=True).input_value() == "1"
    guess_page.locator("#cards").fill("Sol Ring")
    guess_page.get_by_role("button", name="Export list to board scan").click()
    assert guess_page.locator("#cards").input_value().splitlines() == ["3 × Arcane Signet", "Island"]
    guess_page.locator("#analyze").click()
    guess_page.get_by_text("Cards: 4", exact=True).wait_for(timeout=35000)
    counter_note = guess_page.locator(".board-notes li").filter(
        has_text=re.compile(r"Counters on Arcane Signet.*Energy 2"))
    counter_note.wait_for()
    assert "Time 3" in counter_note.inner_text()
    assert "Flying 1" in counter_note.inner_text()
    guess_page.get_by_role("button", name="Edit Island", exact=True).click()
    guess_page.get_by_role("heading", name="Edit Island").wait_for()
    guess_page.get_by_role("button", name="Remove Arcane Signet", exact=True).click()
    assert guess_page.locator("#cards").input_value() == "Island"
    assert guess_page.locator("#reviewed-list li").count() == 1
    assert signet_box.count() == 0
    assert guess_page.locator("#reviewed-list li button").last.inner_text() == "\u00d7"
    assert not guess_page.locator("#scan").count()
    guess_page.close()

    pile = edge.new_page(viewport={"width": 390, "height": 844})
    pile.goto((root / "web/index.html").as_uri())
    pile.route("https://cards.scryfall.io/**", lambda route: route.fulfill(path=fixture))
    pile.evaluate("""() => {
      const visibleTitle = box => Object.assign(box, {partial: 'visible-title'});
      window.detectCardBoxes = async () => [[.1, .10, .28, .80]];
      window.detectBoardPhotoBoxes = (...args) => window.detectCardBoxes(...args);
      window.splitVisibleCards = async () => [
        visibleTitle([.1, .10, .28, .075]),
        visibleTitle([.1, .18, .28, .075]),
        Object.assign([.1, .26, .28, .64], {stackFace: true}),
      ];
      window.recognizeCardBox = async (_, box) => {
        const name = box.stackFace ? 'Mountain' : box[1] < .15 ? '' : 'Plains';
        return {name, candidates: name ? [{name, score: .96}] : []};
      };
    }""")
    pile.locator("#upload").set_input_files(fixture)
    mountain = pile.get_by_role("button", name="Edit Mountain", exact=True)
    mountain.wait_for()
    assert pile.get_by_role("button", name="Edit Plains", exact=True).count() == 1
    assert pile.locator("#reviewed-list li").count() == 2
    assert set(pile.locator("#cards").input_value().splitlines()) == {"2 × Mountain", "Plains"}
    click_frozen_region(pile, .2, .13)
    pile.get_by_role("heading", name="Edit Mountain", exact=True).wait_for()
    mountain_quantity = pile.get_by_label("Quantity", exact=True)
    assert mountain_quantity.input_value() == "2"
    pile.get_by_role("button", name="Increase quantity", exact=True).click()
    assert mountain_quantity.input_value() == "3"
    assert set(pile.locator("#cards").input_value().splitlines()) == {"3 × Mountain", "Plains"}
    pile.get_by_role("button", name="Decrease quantity", exact=True).click()
    assert mountain_quantity.input_value() == "2"
    assert set(pile.locator("#cards").input_value().splitlines()) == {"2 × Mountain", "Plains"}
    pile.close()

    table = edge.new_page(viewport={"width": 390, "height": 844})
    table.goto((root / "web/index.html").as_uri())
    table.get_by_role("heading", name="Player 1's Board", exact=True).wait_for()
    table.locator("#cards").fill("Rhystic Study")
    table.locator("#known-hand").fill("Path to Exile")
    table.locator("#analyze").click()
    table.get_by_text("Bracket estimate: 3 to 5 (visible signals)", exact=True).wait_for()
    assert table.locator('#card-values a').first.get_attribute('href').startswith('https://edhrec.com/')
    table.get_by_role("button", name="Add another board", exact=True).click()
    player_two = table.frame_locator("#other-boards iframe")
    player_two.get_by_role("heading", name="Player 2's Board", exact=True).wait_for()
    player_two.locator("#cards").fill("Roaming Throne")
    player_two.locator("#analyze").click()
    table.wait_for_function("document.querySelector('#table-results').textContent.includes('Path to Exile (pay ward)')")
    assert table.locator("#cards").input_value() == "Rhystic Study"
    assert player_two.locator("#cards").input_value() == "Roaming Throne"
    player_two.locator("body").evaluate("""() => {
      Object.defineProperty(navigator, 'mediaDevices', {value: {
        getUserMedia: async () => {
          const frame = document.createElement('canvas');
          const ctx = frame.getContext('2d');
          const stream = frame.captureStream(10);
          const [track] = stream.getVideoTracks();
          const refresh = setInterval(() => {
            if (track.readyState === 'ended') clearInterval(refresh);
            else ctx.fillRect(0, 0, frame.width, frame.height);
          }, 100);
          return stream;
        }
      }});
    }""")
    player_two.get_by_text("Other scan tools", exact=True).click()
    player_two.get_by_role("button", name="Mass Scan", exact=True).click()
    embedded_camera = player_two.get_by_role("dialog", name="Live camera", exact=True)
    embedded_camera.wait_for()
    expanded = table.locator("#other-boards iframe.camera-frame")
    expanded.wait_for()
    assert expanded.bounding_box() == {"x": 0, "y": 0, **table.viewport_size}
    embedded_camera.get_by_role("button", name="Close camera", exact=True).click()
    expanded.wait_for(state="detached")
    edge.close()
