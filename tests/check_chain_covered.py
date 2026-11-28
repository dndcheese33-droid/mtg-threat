"""Replay a covered card through Chain camera detection, selection, and review."""

import argparse
import base64
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
OCR_RUNTIME = ROOT / ".cache/title-ocr-runtime"


def source_photo():
    size = (218, 305)
    board = Image.new("RGB", (1050, 720), "#674c68")
    with Image.open(ROOT / "data/card-images/580fbbf8-ba7e-4889-a5ea-d066f3ea8cea.jpg") as under:
        board.paste(under.convert("RGB").resize(size), (393, 260))
    with Image.open(ROOT / "data/test-images/8ee443cc-e17a-493b-9c93-1f9e141a30e4.jpg") as front:
        board.paste(front.convert("RGB").resize(size), (393, 115))
    image = BytesIO()
    board.save(image, format="JPEG", quality=89)
    return "data:image/jpeg;base64," + base64.b64encode(image.getvalue()).decode("ascii")


def live_source(page, image):
    page.route("https://**", lambda route: route.abort())

    def cached_runtime(route):
        file = OCR_RUNTIME / route.request.url.rsplit("/", 1)[-1]
        mime = "text/javascript" if file.suffix == ".js" else "application/octet-stream"
        route.fulfill(path=file, headers={"Access-Control-Allow-Origin": "*", "Content-Type": mime})

    page.route("https://cdn.jsdelivr.net/npm/**", cached_runtime)
    page.goto((ROOT / "web/index.html").as_uri())
    page.get_by_text("Other scan tools", exact=True).click()
    page.evaluate("""async source => {
      const photo = new Image(); photo.src = source; await photo.decode();
      window.previewBottoms = [];
      window.reviewedBottoms = [];
      const split = window.splitVisibleCards;
      const recognize = window.recognizeCardBox;
      window.splitVisibleCards = async (frame, box) => {
        const group = await split(frame, box);
        const rules = group.find(item => item.partial === 'visible-rules');
        if (rules) window.previewBottoms.push([...rules]);
        return group;
      };
      window.recognizeCardBox = async (frame, box, ...args) => {
        const result = await recognize(frame, box, ...args);
        if (box.partial === 'visible-rules') window.reviewedBottoms.push(result.name || result.candidates[0]?.name);
        return result;
      };
      navigator.mediaDevices.getUserMedia = async () => {
        const canvas = document.createElement('canvas');
        canvas.width = photo.width; canvas.height = photo.height;
        const context = canvas.getContext('2d');
        context.drawImage(photo, 0, 0);
        const stream = canvas.captureStream(12);
        const [track] = stream.getVideoTracks();
        const timer = setInterval(() => {
          if (track.readyState !== 'live') { clearInterval(timer); return; }
          context.drawImage(photo, 0, 0);
        }, 90);
        return stream;
      };
    }""", image)


def check_camera(browser, image, auto):
    page = browser.new_page(viewport={"width": 920, "height": 650}, has_touch=True)
    live_source(page, image)
    page.get_by_role("button", name="Chain Scan", exact=True).click()
    dialog = page.get_by_role("dialog", name="Live camera", exact=True)
    page.wait_for_function("window.previewBottoms.length > 0")
    if auto:
        dialog.get_by_text("Auto Chain Scan", exact=True).click()
        dialog.get_by_role("button", name="Start Auto Chain Scan", exact=True).click()
        dialog.get_by_text("2 cards captured.", exact=False).wait_for(timeout=20000)
        dialog.get_by_role("button", name="Stop Auto Chain Scan", exact=True).click()
    else:
        x, y = page.evaluate("""() => {
          const video = document.querySelector('#video');
          const [x, y, w, h] = window.previewBottoms.at(-1);
          const bounds = video.getBoundingClientRect();
          const scale = Math.max(bounds.width / video.videoWidth, bounds.height / video.videoHeight);
          return [bounds.left + bounds.width / 2 + (x + w / 2 - .5) * video.videoWidth * scale,
            bounds.top + bounds.height / 2 + (y + h / 2 - .5) * video.videoHeight * scale];
        }""")
        page.mouse.click(x, y)
        dialog.get_by_role("button", name="Capture card", exact=True).click()
        dialog.get_by_text("1 card captured.", exact=False).wait_for()
    dialog.get_by_role("button", name="Done", exact=True).click()
    dialog.wait_for(state="hidden")
    page.wait_for_function("window.reviewedBottoms.includes('Splinter Twin')", timeout=30000)
    assert page.evaluate("window.reviewedBottoms") == ["Splinter Twin"]
    page.get_by_role("button", name="Edit Splinter Twin", exact=True).click()
    page.get_by_text("Text read from the crop", exact=True).click()
    assert "creature" in page.locator(".scan-rules-read").inner_text().lower()
    print(f"{'Auto Chain' if auto else 'Chain'} delivered the detected bottom to OCR.", flush=True)
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.edge)
        for auto in (False, True):
            check_camera(browser, source_photo(), auto)
        browser.close()
