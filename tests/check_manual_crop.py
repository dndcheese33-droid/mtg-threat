"""Exercise manual cropping in a browser using generated photo fixtures."""
import argparse
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
CORNERS = [(0.61, 0.22), (0.84, 0.30), (0.78, 0.80), (0.57, 0.72)]


def photo():
    image = Image.new("RGB", (800, 500), "#ddd4be")
    draw = ImageDraw.Draw(image)
    draw.rectangle((80, 75, 280, 425), fill="#284ca8")
    draw.polygon([(x * image.width, y * image.height) for x, y in CORNERS], fill="#b92832")
    data = BytesIO()
    image.save(data, format="PNG")
    return {"name": "table.png", "mimeType": "image/png", "buffer": data.getvalue()}


def move_handle(page, layer, handle, target):
    frame = layer.bounding_box()
    point = handle.bounding_box()
    page.mouse.move(point["x"] + point["width"] / 2, point["y"] + point["height"] / 2)
    page.mouse.down()
    page.mouse.move(frame["x"] + target[0] * frame["width"], frame["y"] + target[1] * frame["height"], steps=4)
    page.mouse.up()


def check_crop(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    page.goto((ROOT / "web/index.html").as_uri())
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.1, .15, .25, .70]];
      window.cropReads = [];
      window.matchCard = async (image, catalog, ocr) => {
        const [red, green, blue] = image.getContext('2d')
          .getImageData(image.width / 2, image.height / 2, 1, 1).data;
        const name = blue > red ? 'Sol Ring' : 'Arcane Signet';
        window.cropReads.push({width: image.width, height: image.height, red, green, blue, ocr});
        return {name, candidates: [{name, score: .98}]};
      };
    }""")
    upload = page.locator("#upload")
    board = page.locator("#cards")
    start = page.get_by_role("button", name="Add card manually", exact=True)
    upload.set_input_files(photo())
    original = page.get_by_role("button", name="Edit Sol Ring", exact=True)
    original.click()
    page.get_by_role("button", name="Increase quantity").click()
    page.get_by_label("Counter type", exact=True).fill("Energy")
    page.get_by_label("Counter count", exact=True).fill("2")
    page.get_by_role("button", name="Add counter", exact=True).click()
    board.fill("3 × Mountain\n2 × Sol Ring\nRhystic Study\n")
    page.get_by_label("Life totals (comma separated)").fill("28, 36")

    start.click()
    layer = page.get_by_role("group", name="Card corners")
    handles = layer.get_by_role("button")
    assert handles.count() == 4
    first = handles.first
    x = first.evaluate("handle => parseFloat(handle.style.left)")
    first.press("ArrowRight")
    assert abs(first.evaluate("handle => parseFloat(handle.style.left)") - x - 1) < .001
    page.get_by_role("button", name="Cancel", exact=True).click()
    assert layer.is_hidden()
    assert board.input_value() == "3 × Mountain\n2 × Sol Ring\nRhystic Study\n"
    assert page.locator("#frozen-boxes button").count() == 1

    start.click()
    layer.scroll_into_view_if_needed()
    for index, point in enumerate(CORNERS[:3]):
        move_handle(page, layer, handles.nth(index), point)
    frame, handle = layer.bounding_box(), handles.last.bounding_box()
    touch = page.context.new_cdp_session(page)
    target_x = frame["x"] + CORNERS[-1][0] * frame["width"]
    target_y = frame["y"] + CORNERS[-1][1] * frame["height"]
    touch.send("Input.dispatchTouchEvent", {
        "type": "touchStart",
        "touchPoints": [{"x": handle["x"] + handle["width"] / 2, "y": handle["y"] + handle["height"] / 2}],
    })
    touch.send("Input.dispatchTouchEvent", {
        "type": "touchMove", "touchPoints": [{"x": target_x, "y": target_y}],
    })
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    assert abs(handles.last.evaluate("handle => parseFloat(handle.style.left)") - 57) < 1

    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.get_by_role("heading", name="Edit Arcane Signet", exact=True).wait_for()
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study", "Arcane Signet"]
    assert len(page.evaluate("window.cropReads")) == 2
    assert page.evaluate("window.cropReads.at(-1)") == {
        "width": 360, "height": 504, "red": 185, "green": 40, "blue": 50, "ocr": True,
    }
    assert page.locator("#frozen-boxes button").count() == 2
    assert page.get_by_label("Life totals (comma separated)").input_value() == "28, 36"
    page.get_by_role("button", name="Increase quantity").click()
    assert board.input_value().splitlines()[-1] == "2 × Arcane Signet"
    original.click()
    assert page.get_by_label("Quantity", exact=True).input_value() == "2"
    assert page.get_by_label("Energy counter count", exact=True).input_value() == "2"
    page.get_by_role("button", name="Remove Arcane Signet", exact=True).click()
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study"]

    page.evaluate("""() => {
      window.detectCardBoxes = async () => [];
      window.recognizeCardBox = () => new Promise(resolve => { window.finishCrop = resolve; });
    }""")
    upload.set_input_files(photo())
    page.get_by_role("status").filter(has_text="No card boxes found").wait_for()
    start.click()
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.wait_for_function("Boolean(window.finishCrop)")
    upload.set_input_files(photo())
    start.wait_for()
    page.evaluate("""() => {
      window.finishCrop({name: 'Arcane Signet', candidates: []});
    }""")
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study"]
    assert page.locator("#frozen-boxes button").count() == 0

    page.evaluate("window.recognizeCardBox = async () => ({name: '', candidates: []})")
    start.click()
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.get_by_role("heading", name="Choose a card", exact=True).wait_for()
    page.get_by_role("combobox", name="Enter another card name").fill("Island")
    page.get_by_role("button", name="Use typed name", exact=True).click()
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study", "Island"]

    page.evaluate("""() => {
      window.recognizeCardBox = async (frame, box) => {
        if (!box.quad) return {name: '', candidates: []};
        window.capturedCrop = [frame.width, frame.height];
        return {name: 'Mountain', candidates: []};
      };
      navigator.mediaDevices.getUserMedia = async () => {
        const frame = document.createElement('canvas');
        frame.width = 640;
        frame.height = 480;
        const context = frame.getContext('2d');
        const stream = frame.captureStream(10);
        const [track] = stream.getVideoTracks();
        let color = false;
        function draw() {
          if (track.readyState === 'ended') return;
          context.fillStyle = (color = !color) ? 'navy' : 'darkblue';
          context.fillRect(0, 0, frame.width, frame.height);
          requestAnimationFrame(draw);
        }
        draw();
        return stream;
      };
    }""")
    page.get_by_role("button", name="Start live scan", exact=True).click()
    page.get_by_role("button", name="Take photo", exact=True).click()
    page.get_by_role("status").filter(has_text="No card boxes found").wait_for()
    start.click()
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.get_by_role("heading", name="Edit Mountain", exact=True).wait_for()
    assert page.evaluate("window.capturedCrop") == [640, 480]
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study", "Island", "Mountain"]
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        check_crop(playwright.chromium.launch(executable_path=args.edge))
    print("Manual cropping checks passed.")
