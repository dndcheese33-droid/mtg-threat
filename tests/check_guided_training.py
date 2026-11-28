"""Replay the board guide, region layout and reviewed video export in Edge."""

import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
from random import Random
import sys

from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from import_scan_training import import_export

QUADS = [[.17, .26, .15, .36], [.63, .26, .15, .36]]
RIGHT = [470, 49, 970, 349]


def jpeg(image):
    data = BytesIO()
    image.save(data, format="JPEG", quality=96)
    return "data:image/jpeg;base64," + base64.b64encode(data.getvalue()).decode("ascii")


def pictures():
    image = Image.new("RGB", (1000, 600), "#58665f")
    draw = ImageDraw.Draw(image)
    rng = Random(116)
    for _ in range(1100):
        x, y = rng.randrange(1000), rng.randrange(600)
        radius = rng.randrange(2, 8)
        color = tuple(rng.randrange(40, 155) for _ in range(3))
        draw.ellipse((x, y, x + radius, y + radius), fill=color)
    prints = json.loads((ROOT / "src/recognition/art_seed.json").read_text(encoding="utf-8"))
    for (x, y, width, height), name in zip(QUADS, ("Sol Ring", "Arcane Signet"), strict=True):
        local = next(path for printing, card, _ in prints if card == name
                     and (path := ROOT / "data/card-images" / f"{printing}.jpg").is_file())
        with Image.open(local) as card:
            image.paste(card.convert("RGB").resize((round(width * 1000), round(height * 600))),
                        (round(x * 1000), round(y * 600)))
    return [jpeg(image), jpeg(image.crop(RIGHT).resize(image.size))]


def page_for(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    page.set_default_timeout(9000)
    page.route("https://**", lambda route: route.abort())
    page.goto((ROOT / "web/index.html").as_uri())
    return page


def guide(browser, mode="auto"):
    manual = mode in {"manual", "no-outline", "area"}
    page = page_for(browser)
    page.evaluate("""async ({images, boxes, right, mode, manual}) => {
      const [wide, zoom] = await Promise.all(images.map(async url => {
        const photo = new Image(); photo.src = url; await photo.decode(); return photo;
      }));
      const drawFrame = photo => {
        const canvas = document.createElement('canvas');
        canvas.width = 1000;
        canvas.height = 600;
        canvas.getContext('2d').drawImage(photo, 0, 0);
        return canvas;
      };
      const alignment = await boardGuide.registration(drawFrame(wide));
      const fit = alignment.align(drawFrame(zoom));
      if (fit) window.registeredCenter = fit.center;
      alignment.dispose();
      if (mode === 'area') boardGuide.registration = async () => ({
        align() { throw new Error('Fixture alignment failed'); }, dispose() {},
      });
      else if (manual) boardGuide.registration = async () => null;
      const withQuad = box => Object.assign(box, {
        quad: [[box[0],box[1]],[box[0]+box[2],box[1]],[box[0]+box[2],box[1]+box[3]],[box[0],box[1]+box[3]]]
      });
      const [x,y,w,h] = boxes[1];
      const zoomBox = withQuad([(1000*x-right[0])/500,(600*y-right[1])/300,w*2,h*2]);
      window.useZoom = false;
      window.guidedIDCalls = [];
      window.detectBoardPhotoBoxes = async () => mode === 'area' ? [] : boxes.map(box => withQuad([...box]));
      window.detectCardBoxes = async () => {
        if (mode === 'area' && window.useZoom) return [[.16,.16,.26,.60], [.58,.18,.26,.60]];
        return window.useZoom ? (mode === 'no-outline' ? [] : [zoomBox]) : boxes.map(box => withQuad([...box]));
      };
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async (frame, box, catalog, ocr, expanded, turns, options) => {
        window.guidedIDCalls.push({quick: options?.quick, expanded});
        if (mode === 'area') return box[0] < .5 ?
          {name: 'The Reality Chip', candidates: [{name: 'The Reality Chip', score: .96}]} : {name: '', candidates: []};
        const close = box[2] > .20;
        if (close && mode === 'no-outline') return {name: '', candidates: []};
        const name = close ? 'Arcane Signet' : box[0] < .5 ? 'Sol Ring' : 'Command Tower';
        return {name: close && mode === 'auto' ? name : '', candidates: [{name, score: close ? .99 : .73}]};
      };
      window.readReviewCard = async (_, catalog) => {
        if (mode === 'area') {
          const token = catalog.find(entry => entry.name === 'Construct' && entry.tokenId);
          return {name: token?.name || '', candidates: token ? [{name: token.name, score: .90, title: 1}] : []};
        }
        return {name: 'Arcane Signet', candidates: [{name: 'Arcane Signet', score: .95}]};
      };
      const originalCrop = window.cardReviewCrop;
      window.cardReviewCrop = async (result, frame, box) => {
        const crop = await originalCrop(result, frame, box);
        crop.dataset.fixtureCropLeft = box[0];
        return crop;
      };
      Object.defineProperty(document, 'fullscreenEnabled', {value: false});
      navigator.mediaDevices.getUserMedia = async () => {
        const frame = drawFrame(wide);
        const ctx = frame.getContext('2d');
        const stream = frame.captureStream(15);
        const [track] = stream.getVideoTracks();
        const timer = setInterval(() => {
          if (track.readyState === 'ended') clearInterval(timer);
          else {
            ctx.drawImage(window.useZoom ? zoom : wide, 0, 0);
            window.zoomDrawn = window.useZoom;
          }
        }, 100);
        return stream;
      };
    }""", {"images": pictures(), "boxes": QUADS, "right": RIGHT, "mode": mode, "manual": manual})
    center = page.evaluate("window.registeredCenter")
    assert center and abs(center[0] - .72) < .05 and abs(center[1] - .332) < .05, center
    expect(page.locator("#scan-matcher")).to_have_count(0)
    expect(page.locator("#scan-detector")).to_have_count(0)
    page.get_by_role("button", name="Scan board", exact=True).tap()
    camera = page.get_by_role("dialog", name="Live camera", exact=True)
    camera.get_by_role("button", name="Capture full board", exact=True).tap()
    target = camera.get_by_label("Close-up target", exact=True)
    expect(target).to_be_visible()
    if mode == "area":
        page.evaluate("window.useZoom = true")
        page.wait_for_function("window.zoomDrawn")
        camera.get_by_role("button", name="Capture close-up now", exact=True).tap()
        expect(camera.get_by_role("status")).to_contain_text("2 crops saved.")
        camera.get_by_role("button", name="Review scans", exact=True).tap()
        expect(page.get_by_role("heading", name="Choose a card", exact=True)).to_be_visible()
        page.get_by_role("button", name="Read card text", exact=True).tap()
        page.get_by_role("button", name="Construct (token)", exact=True).tap()
        assert page.locator("#cards").input_value().splitlines() == ["The Reality Chip", "Construct (token)"]
        assert page.evaluate("guidedIDCalls.length === 2 && guidedIDCalls.every(call => call.quick && !call.expanded)")
        page.close()
        return
    overview = camera.locator("#guide-overview")
    size = overview.bounding_box()
    overview.tap(position={"x": size["width"] * .705, "y": size["height"] * .40})
    assert target.locator("option:checked").inner_text() == "Command Tower"
    if manual:
        target.select_option(label="Sol Ring")
        assert target.locator("option:checked").inner_text() == "Sol Ring"
        target.select_option(label="Command Tower")
    page.evaluate("window.useZoom = true")
    if manual:
        page.wait_for_function("window.zoomDrawn")
        camera.get_by_role("button", name="Capture close-up now", exact=True).tap()
    page.wait_for_function("document.querySelector('#guide-target option:checked')?.textContent === 'Sol Ring'", timeout=20000)
    camera.get_by_role("button", name="Review scans", exact=True).tap()
    camera.wait_for(state="hidden")
    assert page.evaluate("guidedIDCalls.length >= 3 && guidedIDCalls.every(call => call.quick && !call.expanded)")
    if mode == "no-outline":
        page.get_by_role("button", name="Review unidentified card 2", exact=True).tap()
        expect(page.get_by_role("heading", name="Choose a card", exact=True)).to_be_visible()
        page.get_by_role("button", name="Read card text", exact=True).tap()
    if mode != "auto":
        expect(page.get_by_role("heading", name="Best guess: Arcane Signet", exact=True)).to_be_visible()
        expect(page.get_by_text("Linked close-up", exact=True)).to_be_visible()
        page.get_by_role("button", name="Arcane Signet", exact=True).tap()
    expect(page.get_by_role("button", name="Edit Arcane Signet", exact=True)).to_be_visible()
    linked = page.get_by_role("button", name="Open Arcane Signet from scan", exact=True)
    expect(linked).to_be_visible()
    assert .6 < linked.evaluate("el => parseFloat(el.style.left) / 100") < .67
    linked.tap()
    preview = page.get_by_label("Captured card preview", exact=True)
    expect(preview).to_be_visible()
    assert .25 < float(preview.get_attribute("data-fixture-crop-left")) < .4
    assert page.locator("#cards").input_value().splitlines() == ["Sol Ring", "Arcane Signet"]
    expect(page.get_by_role("button", name="Download training data", exact=True)).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.close()


def duplicate_boxes(browser):
    page = page_for(browser)
    page.evaluate("""() => {
      const boxes = [[.34,.18,.27,.60], [.55,.27,.27,.60], [.554,.275,.27,.60]];
      const scores = [.93, .98, .89];
      window.detectBoardPhotoBoxes = async () => boxes;
      window.splitVisibleCards = async (_, box) => [box];
      window.orientBoardFrame = (frame, boxes) => ({frame, boxes});
      window.recognizeCardBox = async (_, box) => ({name: 'The Reality Chip',
        candidates: [{name: 'The Reality Chip', score: scores[boxes.indexOf(box)]}]});
    }""")
    payload = base64.b64decode(pictures()[0].split(",", 1)[1])
    page.locator("#upload").set_input_files({"name": "overlapping-scan.jpg", "mimeType": "image/jpeg", "buffer": payload})
    cleanup = page.get_by_role("button", name="Remove duplicate boxes", exact=True)
    chip = page.get_by_role("button", name="Open The Reality Chip from scan", exact=True)
    expect(cleanup).to_be_visible()
    expect(chip).to_have_count(3)
    cleanup.tap()
    expect(chip).to_have_count(2)
    assert chip.evaluate_all("boxes => boxes.map(box => parseFloat(box.style.left))") == [34, 55]
    undo = page.get_by_role("button", name="Undo card dismissal", exact=True)
    undo.tap()
    expect(chip).to_have_count(3)
    cleanup.tap()
    chip.first.press("Enter")
    typed = page.get_by_role("combobox", name="Enter another card name", exact=True)
    typed.fill("Construct")
    typed.press("Enter")
    expect(page.get_by_role("button", name="Open Construct (token) from scan", exact=True)).to_be_visible()
    expect(chip).to_have_count(1)
    assert page.locator("#cards").input_value().splitlines() == ["Construct (token)", "The Reality Chip"]
    page.close()


def layout(browser):
    page = page_for(browser)
    cases = page.evaluate("""() => {
      const canvas = document.createElement('canvas'); canvas.width = 420; canvas.height = 440;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#24362c'; ctx.fillRect(0,0,420,440);
      const text = (x, y) => {
        ctx.fillStyle = '#e5dbbf'; ctx.fillRect(x,y,130,76);
        ctx.fillStyle = '#544946'; ctx.font = '9px serif';
        ctx.filter = 'blur(1px)';
        for (let row=0; row<5; row++) ctx.fillText('Draw a card then you may discard', x+8, y+13+row*11);
        ctx.filter = 'none';
      };
      const art = (x,y) => {
        for (let j=0;j<12;j++) for (let i=0;i<17;i++) {
          ctx.fillStyle = ['#e05423','#2c65ba','#789c30','#6c1467'][(i*7+j*9+i*j)%4];
          ctx.fillRect(x+i*8,y+j*6,8,6);
        }
      };
      text(10,10); art(200,10);
      art(10,190); text(10,273);
      const box = (x,y,w,h) => [x/420,y/440,w/420,h/440];
      return [[10,10,130,76],[200,10,136,72],[10,185,133,176]]
        .map(rect => cropRegionLayout(canvas, box(...rect)));
    }""")
    assert cases == ["visible-rules", "visible-art", "portrait"], cases
    page.close()


def video(browser, record=False):
    page = page_for(browser)
    data = page.evaluate("""async record => {
      const canvas = document.createElement('canvas'); canvas.width = 800; canvas.height = 500;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#56675f'; ctx.fillRect(0,0,800,500);
      const poses = [[.05,.18,.15,.37],[.28,.18,.15,.37],[.52,.18,.15,.37],[.75,.18,.15,.37]];
      for (const [i,[x,y,w,h]] of poses.entries()) {
        ctx.fillStyle = ['#78571f','#162bb3','#b74022','#922f74'][i];
        ctx.fillRect(x*800,y*500,w*800,h*500);
      }
      window.detectBoardPhotoBoxes = async () => poses.map(box => [...box]);
      window.splitVisibleCards = async (_,box) => [box];
      window.recognizeCardBox = async (_,box, __, ocr, expanded, turns) => {
        const i = box[0] < .23 ? 0 : box[0] < .49 ? 1 : box[0] < .7 ? 2 : 3;
        const name = ['Sol Ring','Island','Command Tower','Sol Ring'][i];
        return {name: !i ? name : '', candidates: [{name, score: [.99,.72,.86,.88][i]}], cropTurns: turns || 0};
      };
      window.rotateCardMatch = async () => ({name: '', candidates: [{name: 'Command Tower', score: .87}]});
      if (record) {
        Object.defineProperty(document, 'fullscreenEnabled', {value: false});
        navigator.mediaDevices.getUserMedia = async () => {
          const stream = canvas.captureStream(10);
          const [track] = stream.getVideoTracks();
          window.fixtureVideoTrack = track;
          window.fixtureVideoTicks = 0;
          const timer = setInterval(() => {
            if (track.readyState === 'ended') clearInterval(timer);
            else {
              ctx.fillStyle = ++window.fixtureVideoTicks % 2 ? '#ddd' : '#555';
              ctx.fillRect(320, 420, 15, 15);
            }
          }, 100);
          return stream;
        };
        return;
      }
      const stream = canvas.captureStream(10);
      const recorder = new MediaRecorder(stream);
      const chunks = [];
      const captured = new Promise(resolve => {
        recorder.ondataavailable = event => chunks.push(event.data);
        recorder.onstop = () => resolve(new Blob(chunks, {type: recorder.mimeType}));
      });
      recorder.start();
      for (let i=0;i<13;i++) {
        ctx.fillStyle = i%2 ? '#ddd' : '#555';
        ctx.fillRect(320, 420, 15, 15);
        await new Promise(resolve => setTimeout(resolve,100));
      }
      recorder.stop();
      stream.getTracks().forEach(track => track.stop());
      return Array.from(new Uint8Array(await (await captured).arrayBuffer()));
    }""", record)
    page.get_by_text("Other scan tools", exact=True).click()
    if record:
        page.get_by_role("button", name="Record training video", exact=True).tap()
        camera = page.get_by_role("dialog", name="Live camera", exact=True)
        camera.get_by_role("button", name="Start recording", exact=True).tap()
        page.wait_for_function("window.fixtureVideoTicks >= 14")
        camera.get_by_role("button", name="Stop recording and scan", exact=True).tap()
        page.wait_for_function("window.fixtureVideoTrack.readyState === 'ended'")
    else:
        page.locator("#training-video").set_input_files({"name": "training.webm", "mimeType": "video/webm", "buffer": bytes(data)})
    heading = page.locator("#suggestions h3")
    expect(heading).to_have_text("Best guess: Command Tower", timeout=14000)
    expect(page.locator("#pending-scan-list").get_by_role("button", name="Review Sol Ring", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Rotate and rematch", exact=True).click()
    page.get_by_role("button", name="Command Tower", exact=True).click()
    expect(heading).to_have_text("Best guess: Island")
    page.get_by_role("button", name="Not a card", exact=True).click()
    with page.expect_download() as pending:
        page.get_by_role("button", name="Download training data", exact=True).click()
    export = pending.value.path()
    report = json.loads(export.read_text(encoding="utf-8"))
    labels = [label for frame in report["frames"] for label in frame["annotations"]]
    assert [(entry["label"], entry["name"], entry["quarterTurns"]) for entry in labels] == [
        ("not-a-card", None, 0), ("confirmed", "Command Tower", 1)]
    assert all(entry["initial"]["suggestions"] and len(entry["selection"]["quad"]) == 4 for entry in labels)
    suffix = "recording" if record else "video"
    fixture = ROOT / f".cache/guided-training-{suffix}.json"
    fixture.write_bytes(export.read_bytes())
    manifest = import_export(fixture, ROOT / f".cache/guided-training-{suffix}-import")
    imported = json.loads(manifest.read_text(encoding="utf-8"))
    assert imported["split"] == "training" and imported["frames"][0]["annotations"][-1]["quarter_turns"] == 1
    page.close()


def main():
    checks = {"guide": guide, "guide-manual": lambda browser: guide(browser, "manual"),
              "guide-uncertain": lambda browser: guide(browser, "uncertain"),
              "guide-no-outline": lambda browser: guide(browser, "no-outline"),
              "guide-area": lambda browser: guide(browser, "area"), "duplicates": duplicate_boxes,
              "layout": layout, "video": video, "record": lambda browser: video(browser, record=True)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=checks)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        checks[args.check](browser)
        browser.close()
    print(f"{args.check} fixture passed.", flush=True)


if __name__ == "__main__":
    main()
