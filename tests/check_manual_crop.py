"""Exercise manual cropping in a browser using generated photo fixtures."""
import argparse
import json
from io import BytesIO
from math import cos, radians, sin
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright

from check_visible_rules import use_cached_ocr


ROOT = Path(__file__).resolve().parents[1]
CORNERS = [(0.61, 0.22), (0.84, 0.30), (0.78, 0.80), (0.57, 0.72)]


def open_crop_fixture(page, *, developer=False):
    url = (ROOT / "web/index.html").as_uri()
    page.goto(url + ("?dev=1" if developer else ""))
    page.locator("#scan-tools").evaluate("details => { details.open = true; }")
    page.evaluate("() => { window.detectBoardPhotoBoxes = (...args) => window.detectCardBoxes(...args); }")


def photo(*, mark_corner=False):
    image = Image.new("RGB", (800, 500), "#ddd4be")
    draw = ImageDraw.Draw(image)
    draw.rectangle((80, 75, 280, 425), fill="#284ca8")
    if mark_corner:
        draw.rectangle((90, 90, 116, 119), fill="#d22629")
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
    open_crop_fixture(page)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.1, .15, .25, .70]];
      window.cropReads = [];
      window.matchCardArtwork = async () => [];
      window.matchTokenArtwork = () => [];
      window.matchCard = async (image, catalog, ocr, inset) => {
        const [red, green, blue] = image.getContext('2d')
          .getImageData(image.width / 2, image.height / 2, 1, 1).data;
        const name = blue > red ? 'Sol Ring' : 'Arcane Signet';
        window.cropReads.push({width: image.width, height: image.height, red, green, blue, ocr});
        if (name === 'Arcane Signet' && !inset) {
          window.selectedCropPixels = image.toDataURL();
          return {name: '', candidates: []};
        }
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
    page.locator("#board-more summary").click()
    page.locator("#life").fill("28, 36")

    start.click()
    layer = page.get_by_role("group", name="Card corners")
    handles = layer.get_by_role("button")
    assert handles.count() == 4
    first = handles.first
    x = first.evaluate("handle => parseFloat(handle.style.left)")
    first.press("ArrowRight")
    assert abs(first.evaluate("handle => parseFloat(handle.style.left)") - x - 100 / 800) < .001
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
    captured = page.locator(".captured-card canvas")
    assert captured.evaluate("canvas => canvas.toDataURL() === window.selectedCropPixels")
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study", "Arcane Signet"]
    assert page.evaluate("window.cropReads.at(-1)") == {
        "width": 360, "height": 504, "red": 185, "green": 40, "blue": 50, "ocr": True,
    }
    assert page.locator("#frozen-boxes button").count() == 2
    assert page.locator("#life").input_value() == "28, 36"
    page.get_by_role("button", name="Increase quantity").click()
    assert board.input_value().splitlines()[-1] == "2 × Arcane Signet"
    original.click()
    assert page.get_by_label("Quantity", exact=True).input_value() == "2"
    assert page.get_by_label("Energy counter count", exact=True).input_value() == "2"
    page.get_by_role("button", name="Remove Arcane Signet", exact=True).click()
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study"]

    page.evaluate("""() => {
      window.detectCardBoxes = async () => [];
      window.recognizeCardBox = (_frame, _box, _catalog, ocr) => ocr
        ? new Promise(resolve => { window.finishCrop = resolve; })
        : Promise.resolve({name: '', candidates: []});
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
    page.get_by_role("combobox", name="Enter another card name", exact=True).press("Enter")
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
    page.locator("#camera").click()
    page.get_by_role("button", name="Take photo", exact=True).click()
    page.get_by_role("status").filter(has_text="No card boxes found").wait_for()
    start.click()
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.get_by_role("heading", name="Edit Mountain", exact=True).wait_for()
    assert page.evaluate("window.capturedCrop") == [640, 480]
    assert board.input_value().splitlines() == ["3 × Mountain", "2 × Sol Ring", "Rhystic Study", "Island", "Mountain"]
    page.close()


def check_adjust(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    open_crop_fixture(page)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.1, .15, .25, .70]];
      window.splitVisibleCards = async (_, box) => [box];
      window.adjustmentReads = [];
      window.cropKinds = [];
      window.recognizeCardBox = async (_, box, catalog, ocr) => {
        const center = box.quad
          ? box.quad.reduce((sum, point) => sum + point[0], 0) / 4
          : box[0] + box[2] / 2;
        const name = center > .5 ? 'Arcane Signet' : 'Sol Ring';
        window.adjustmentReads.push({name, ocr});
        window.cropKinds.push(box.partial || 'full');
        return {name: ocr ? name : '', candidates: [{name, score: ocr ? .98 : .85}]};
      };
    }""")
    page.locator("#upload").set_input_files(photo())
    board = page.locator("#cards")
    boxes = page.locator("#frozen-boxes button")
    page.get_by_role("button", name="Open Sol Ring from scan", exact=True).click()
    quantity = page.get_by_label("Quantity", exact=True)
    quantity.fill("2")
    page.get_by_label("Counter type", exact=True).fill("Energy")
    page.get_by_label("Counter count", exact=True).fill("3")
    page.get_by_role("button", name="Add counter", exact=True).click()
    assert board.input_value() == "2 × Sol Ring"

    adjust = page.get_by_role("button", name="Adjust edges", exact=True)
    preview = page.locator(".captured-card-preview")
    size = preview.bounding_box()
    assert abs(size["width"] / size["height"] - 488 / 680) < .001
    adjust.press("Enter")
    dialog = page.get_by_role("dialog", name="Adjust card", exact=True)
    assert dialog.bounding_box() == {"x": 0, "y": 0, **page.viewport_size}
    assert dialog.locator("#manual-crop button:focus-visible").count() == 0
    kind = dialog.locator("#crop-kind")
    assert kind.inner_text() == "Full card"
    for label, region in [("Half card (top)", "visible-art"), ("Half card (bottom)", "attachment-bottom"),
                          ("Full card", "full")]:
        kind.tap()
        assert kind.inner_text() == label
        page.wait_for_function("region => cropKinds.at(-1) === region", arg=region)
    best_guess = page.locator("#crop-guesses li").first
    expect(best_guess).to_have_attribute("title", "Sol Ring")
    layer = page.get_by_role("group", name="Card corners")
    handles = layer.get_by_role("button")
    first = handles.first
    handle_left = "handle => parseFloat(handle.style.left)"
    starting_x = first.evaluate(handle_left)
    assert abs(starting_x - 10) < .01
    assert first.evaluate("""handle => {
      const dot = getComputedStyle(handle, '::after');
      return [dot.backgroundColor, dot.borderTopWidth];
    }""") == ["rgb(245, 198, 95)", "0px"]

    assert dialog.locator("#crop-angle-left, #crop-angle-right").count() == 0
    first.press("ArrowRight")
    assert abs(first.evaluate(handle_left) - starting_x - 100 / 800) < .001
    first.press("Shift+ArrowRight")
    assert abs(first.evaluate(handle_left) - starting_x - 1100 / 800) < .001
    first.click()
    assert first.get_attribute("aria-pressed") == "true"
    assert first.evaluate("handle => getComputedStyle(handle, '::after').backgroundColor") == "rgb(0, 255, 0)"
    layer.scroll_into_view_if_needed()
    frame = layer.bounding_box()
    x, y = frame["x"] + frame["width"] / 2, frame["y"] + frame["height"] / 2
    before_drag = first.evaluate(handle_left)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 48, y, steps=4)
    page.mouse.up()
    assert abs(first.evaluate(handle_left) - before_drag - 100 * 12 / frame["width"]) < .2

    for handle, point in zip(handles.all(), CORNERS, strict=True):
        move_handle(page, layer, handle, point)
    expect(best_guess).to_have_attribute("title", "Arcane Signet")
    reads_before_submit = page.evaluate("window.adjustmentReads")
    assert reads_before_submit[-1] == {"name": "Arcane Signet", "ocr": True}
    assert board.input_value() == "2 × Sol Ring"
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.wait_for_function("document.activeElement === document.querySelector('#reviewed h4')")
    assert page.locator("#suggestions h3").count() == 0
    assert page.locator("#scan-match p").inner_text() == "Matched Arcane Signet. No cards left to review."
    page.wait_for_function("""() => {
      const crop = document.querySelector('#scan-match canvas');
      if (!crop || crop.width > 192 || crop.height > 192) return false;
      const [red, , blue] = crop.getContext('2d').getImageData(crop.width / 2, crop.height / 2, 1, 1).data;
      return red > blue;
    }""")
    assert boxes.count() == 1
    assert page.locator("#reviewed-list li").count() == 1
    assert board.input_value() == "2 × Arcane Signet"
    page.get_by_role("button", name="Open Arcane Signet from scan", exact=True).click()
    assert quantity.input_value() == "2"
    assert page.get_by_label("Energy counter count", exact=True).input_value() == "3"
    assert page.evaluate("window.adjustmentReads") == reads_before_submit

    adjust.click()
    expect(best_guess).to_have_attribute("title", "Arcane Signet")
    assert abs(first.evaluate(handle_left) - CORNERS[0][0] * 100) < 1
    page.keyboard.press("Escape")
    assert dialog.is_hidden()
    assert adjust.evaluate("button => document.activeElement === button")
    page.get_by_role("heading", name="Edit Arcane Signet", exact=True).wait_for()
    captured = page.locator(".captured-card-preview canvas")
    captured.wait_for()
    width = captured.evaluate("canvas => canvas.width")
    height = captured.evaluate("canvas => canvas.height")
    assert captured.evaluate("canvas => getComputedStyle(canvas).objectFit") == "fill"
    review_kind = page.locator(".comparison-actions .crop-kind")
    untapped = page.get_by_role("button", name="Untapped", exact=True)
    assert review_kind.bounding_box()["y"] < untapped.bounding_box()["y"]
    untapped.tap()
    page.get_by_role("button", name="Tapped", exact=True).wait_for()
    assert captured.evaluate("canvas => [canvas.width, canvas.height]") == [height, width]
    for label, part in [("Half card (top)", "top"), ("Half card (bottom)", "bottom"), ("Full card", None)]:
        review_kind.tap()
        page.locator(".comparison-actions").get_by_role("button", name=label, exact=True).wait_for()
        assert preview.get_attribute("data-part") == part
        assert page.get_by_role("button", name="Tapped", exact=True).get_attribute("aria-pressed") == "true"
    assert board.input_value() == "2 × Arcane Signet"
    page.close()


def check_crop_gestures(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    open_crop_fixture(page)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.35, .22, .30, .56]];
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async () => ({name: 'Sol Ring', candidates: []});
    }""")
    page.locator("#upload").set_input_files(photo())
    page.get_by_role("button", name="Open Sol Ring from scan", exact=True).click()
    original_photo = page.locator("#frozen")
    original_size = original_photo.bounding_box()
    page.get_by_role("button", name="Adjust edges", exact=True).click()
    layer = page.get_by_role("group", name="Card corners")
    assert layer.evaluate("""element => getComputedStyle(element).userSelect === 'none' &&
      !element.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true})) &&
      window.getSelection().isCollapsed""")
    layer.scroll_into_view_if_needed()
    frame = layer.bounding_box()
    handles = layer.get_by_role("button")
    touch = page.context.new_cdp_session(page)

    def corners(rect=None):
        rect = frame if rect is None else rect
        return [
            (rect["x"] + x / 100 * rect["width"], rect["y"] + y / 100 * rect["height"])
            for x, y in handles.evaluate_all(
                "handles => handles.map(handle => [parseFloat(handle.style.left), parseFloat(handle.style.top)])")
        ]

    def gesture(start, end):
        for event, points in [("touchStart", start), ("touchMove", end), ("touchEnd", [])]:
            touch.send("Input.dispatchTouchEvent", {
                "type": event,
                "touchPoints": [{"x": x, "y": y, "id": index} for index, (x, y) in enumerate(points)],
            })

    def assert_corners(actual, expected):
        for (x, y), (expected_x, expected_y) in zip(actual, expected, strict=True):
            assert abs(x - expected_x) < 2 and abs(y - expected_y) < 2, (actual, expected)

    initial = corners()
    center_x = sum(x for x, _ in initial) / 4
    center_y = sum(y for _, y in initial) / 4
    dx, dy = 19, -11
    gesture([(center_x, center_y)], [(center_x + dx, center_y + dy)])
    translated = corners()
    assert_corners(translated, [(x + dx, y + dy) for x, y in initial])

    center_x += dx
    center_y += dy
    spread, scale = 28, 1.2
    angle = radians(22)
    a, b = scale * cos(angle), scale * sin(angle)

    # Use display pixels so the expected transform accounts for the image aspect ratio.
    def rotate_and_scale(x, y):
        return (center_x + a * (x - center_x) - b * (y - center_y),
                center_y + b * (x - center_x) + a * (y - center_y))

    fingers = [(center_x - spread, center_y), (center_x + spread, center_y)]
    gesture(fingers, [rotate_and_scale(x, y) for x, y in fingers])
    assert_corners(corners(), [rotate_and_scale(x, y) for x, y in translated])

    before_shrink = corners()
    viewport = page.locator("#manual-crop-viewport")
    viewport_before = viewport.bounding_box()
    shrink = .35
    gesture(fingers, [(center_x + shrink * (x - center_x), y) for x, y in fingers])
    page.wait_for_function(
        "width => document.querySelector('#manual-crop').getBoundingClientRect().width > width * 1.3",
        arg=frame["width"],
    )
    assert viewport.bounding_box() == viewport_before
    assert_corners(corners(), [(center_x + shrink * (x - center_x), center_y + shrink * (y - center_y))
                               for x, y in before_shrink])
    zoomed = layer.bounding_box()
    assert layer.locator("canvas").bounding_box() == zoomed
    zoomed_corners = corners(zoomed)
    center_x = sum(x for x, _ in zoomed_corners) / 4
    center_y = sum(y for _, y in zoomed_corners) / 4
    before_pan = corners()
    gesture([(center_x, center_y)], [(center_x + dx, center_y + dy)])
    zoom = zoomed["width"] / frame["width"]
    assert_corners(corners(), [(x + dx / zoom, y + dy / zoom) for x, y in before_pan])

    zoom_controls = page.get_by_role("group", name="Crop view controls")
    zoom_in = zoom_controls.get_by_role("button", name="Zoom in", exact=True)
    zoom_out = zoom_controls.get_by_role("button", name="Zoom out", exact=True)
    before_zoom_buttons = corners()
    assert zoom_controls.bounding_box()["y"] >= viewport_before["y"] + viewport_before["height"]
    for _ in range(6):
        if zoom_out.is_disabled():
            break
        zoom_out.tap()
    assert zoom_out.is_disabled()
    assert layer.bounding_box() == viewport_before
    assert_corners(corners(), before_zoom_buttons)

    zoom_in.press("Enter")
    assert abs(layer.bounding_box()["width"] / frame["width"] - 1.5) < .005
    assert_corners(corners(), before_zoom_buttons)
    zoom_out.tap()
    assert layer.bounding_box() == viewport_before
    assert zoom_out.is_disabled()

    page.get_by_role("button", name="Cancel", exact=True).click()
    assert viewport.is_hidden()
    assert zoom_controls.is_hidden()
    restored_size = original_photo.bounding_box()
    assert restored_size["width"] == original_size["width"]
    assert restored_size["height"] == original_size["height"]
    page.close()


def check_crop_margin_drag(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page.route("https://**", lambda route: route.abort())
    preview = photo()["buffer"]
    page.route("https://cards.scryfall.io/**", lambda route: route.fulfill(content_type="image/png", body=preview))
    open_crop_fixture(page)
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.25, .36, .5, .26]];
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async () => ({name: 'Sol Ring', candidates:
        ['Sol Ring', 'Arcane Signet', 'Lightning Greaves', 'Swiftfoot Boots', 'Splinter Twin', 'Island']
          .map((name, index) => ({name, score: .99 - .02 * index}))});
    }""")
    data = BytesIO()
    Image.new("RGB", (600, 1600), "#363d37").save(data, "PNG")
    page.locator("#upload").set_input_files({"name": "portrait.png", "mimeType": "image/png", "buffer": data.getvalue()})
    page.get_by_role("button", name="Open Sol Ring from scan", exact=True).tap()
    page.get_by_role("button", name="Adjust edges", exact=True).tap()
    guesses = page.locator("#crop-guesses")
    expect(guesses.locator("img")).to_have_count(5)
    assert guesses.locator("img").evaluate_all("images => images.map(image => image.alt)") == [
        "Sol Ring", "Arcane Signet", "Lightning Greaves", "Swiftfoot Boots", "Splinter Twin",
    ]
    layer = page.locator("#manual-crop")
    handles = layer.get_by_role("button")
    view = page.locator("#manual-crop-viewport").bounding_box()
    frame = layer.bounding_box()
    touch = page.context.new_cdp_session(page)

    def points():
        return handles.evaluate_all("handles => handles.map(({style}) => [parseFloat(style.left), parseFloat(style.top)])")

    def drag(x, y, dx, dy):
        for event, point in (("touchStart", (x, y)), ("touchMove", (x + dx, y + dy)), ("touchEnd", None)):
            touch.send("Input.dispatchTouchEvent", {"type": event,
                       "touchPoints": [{"x": point[0], "y": point[1]}] if point else []})

    handles.first.tap()
    expect(handles.first).to_have_attribute("aria-pressed", "true")
    left = view["x"] / 2
    right = (390 + view["x"] + view["width"]) / 2
    y = view["y"] + view["height"] * .5
    before = points()
    drag(left, y, 0, 32)
    after = points()
    assert abs(after[0][1] - before[0][1] - 800 / frame["height"]) < .2
    assert after[1:] == before[1:]

    x = frame["x"] + .5 * frame["width"]
    drag(x, y, 12, 0)
    assert layer.evaluate("layer => layer.classList.contains('crop-selected')")
    expect(handles.first).to_have_attribute("aria-pressed", "false")
    moved = points()
    for (x1, y1), (x0, y0) in zip(moved, after, strict=True):
        assert abs(x1 - x0 - 1200 / frame["width"]) < .2 and abs(y1 - y0) < .2
    for margin in (right, left):
        drag(margin, y, 0, 24)
    moved_again = points()
    for (x1, y1), (x0, y0) in zip(moved_again, moved, strict=True):
        assert abs(x1 - x0) < .2 and abs(y1 - y0 - 4800 / frame["height"]) < .2
    page.close()


def check_rotated_adjust(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    open_crop_fixture(page)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.1, .15, .25, .70]];
      window.splitVisibleCards = async (_, box) => [box];
      window.cropCornerColors = canvas => {
        const ctx = canvas.getContext('2d');
        return [[.1,.1],[.9,.1],[.9,.9],[.1,.9]].map(([x,y]) =>
          [...ctx.getImageData(x*canvas.width, y*canvas.height, 1, 1).data]);
      };
      window.matchCard = async canvas => {
        window.matchedCorners = window.cropCornerColors(canvas);
        return {name: 'Sol Ring', candidates: [{name: 'Sol Ring', score: .98}]};
      };
      const recognize = window.recognizeCardBox;
      window.recognizeCardBox = (frame, box, catalog, ocr, ...options) => {
        if (ocr && box.quad) window.adjustedSourceQuad = box.quad;
        return recognize(frame, box, catalog, ocr, ...options);
      };
    }""")
    page.locator("#upload").set_input_files(photo(mark_corner=True))
    page.get_by_role("button", name="Open Sol Ring from scan", exact=True).click()
    preview = page.locator(".captured-card-preview canvas")
    corner_colors = "canvas => window.cropCornerColors(canvas)"
    original = preview.evaluate(corner_colors)
    assert original[0] != original[1]
    rotate = page.get_by_role("button", name="Rotate left and rematch", exact=True)
    clockwise = page.get_by_role("button", name="Rotate right and rematch", exact=True)
    assert (rotate.locator("path").get_attribute("d") ==
            page.locator("#crop-rotate-counterclockwise path").get_attribute("d"))
    assert (clockwise.locator("path").get_attribute("d") ==
            page.locator("#crop-rotate-clockwise path").get_attribute("d"))
    left, right = rotate.bounding_box(), clockwise.bounding_box()
    assert right["x"] >= left["x"] + left["width"] and abs(right["y"] - left["y"]) < 1
    landscape_preview = """() => {
      const canvas = document.querySelector('.captured-card canvas');
      return canvas && canvas.width > canvas.height;
    }"""
    clockwise.click()
    page.wait_for_function(landscape_preview)
    assert preview.evaluate(corner_colors) == original[-1:] + original[:-1]
    assert page.evaluate("window.matchedCorners") == original[-1:] + original[:-1]
    rotate.click()
    page.wait_for_function(f"!({landscape_preview})() && !!document.querySelector('.captured-card canvas')")
    assert preview.evaluate(corner_colors) == original
    rotate.click()
    page.wait_for_function(landscape_preview)
    expected = original[1:] + original[:1]
    assert preview.evaluate(corner_colors) == expected
    assert page.evaluate("window.matchedCorners") == expected
    adjust = page.get_by_role("button", name="Adjust edges", exact=True)
    adjust.click()

    layer = page.get_by_role("group", name="Card corners")
    frame = layer.bounding_box()
    assert abs(frame["width"] / frame["height"] - 500 / 800) < .005
    source = layer.locator("canvas")
    assert source.evaluate("""canvas => {
      const transform = new DOMMatrix(getComputedStyle(canvas).transform);
      return transform.a === 0 && transform.b === -1 && transform.c === 1 && transform.d === 0;
    }""")
    source_bounds = source.bounding_box()
    assert all(abs(frame[k] - source_bounds[k]) < .1 for k in frame)
    zoom_in = page.get_by_role("button", name="Zoom in", exact=True)
    zoom_out = page.get_by_role("button", name="Zoom out", exact=True)
    zoom_in.tap()
    assert abs(layer.bounding_box()["width"] / frame["width"] - 1.5) < .005
    zoom_out.tap()
    restored = layer.bounding_box()
    viewport = page.locator("#manual-crop-viewport").bounding_box()
    assert all(abs(restored[k] - viewport[k]) < .1 for k in restored)
    assert all(abs(frame[k] - restored[k]) < .1 for k in ("width", "height"))
    first = layer.get_by_role("button", name="Top left corner")
    left = "handle => parseFloat(handle.style.left)"
    assert abs(first.evaluate(left) - 15) < .001
    first.press("Shift+ArrowRight")
    assert abs(first.evaluate(left) - 17) < .001
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.wait_for_function("document.activeElement === document.querySelector('#reviewed h4')")
    page.get_by_role("button", name="Open Sol Ring from scan", exact=True).click()
    page.wait_for_function("""() => {
      const canvas = document.querySelector('.captured-card canvas');
      return canvas?.width === 504 && canvas.height === 360;
    }""")
    assert any(abs(x - .35) < .001 and abs(y - .17) < .001
               for x, y in page.evaluate("window.adjustedSourceQuad"))

    adjust.click()
    assert abs(first.evaluate(left) - 17) < .001
    page.get_by_role("button", name="Cancel", exact=True).click()
    assert page.locator("#frozen").is_visible()
    page.close()


def check_rules_submit(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    open_crop_fixture(page)
    reference = BytesIO()
    Image.new("RGB", (488, 680), "#284ca8").save(reference, format="PNG")
    page.route("https://cards.scryfall.io/**", lambda route:
               route.fulfill(content_type="image/png", body=reference.getvalue()))
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [];
      window.recognizeCardBox = async (_, box, catalog, ocr) => {
        if (!ocr) return {name: '', candidates: []};
        window.rulesMode = box.partial;
        await new Promise(resolve => { window.completeRulesScan = resolve; });
        const top = window.attachmentCropTop;
        return {name: 'Sol Ring', candidates: [{name: 'Sol Ring', score: .92, region: 'attachment-rules',
          referenceBounds: [0, top, 1, 1 - top], sampleBounds: [0, 0, 1, 1]}]};
      };
    }""")
    page.locator("#upload").set_input_files(photo())
    start = page.get_by_role("button", name="Add card manually", exact=True)
    start.click()
    layer = page.get_by_role("group", name="Card corners")
    layer.scroll_into_view_if_needed()
    normal_submit = page.locator("#scan-selection")
    rules_submit = page.locator("#scan-rules-text")
    move_handle(page, layer, layer.get_by_role("button", name="Top left corner"), (.9, .9))
    assert normal_submit.is_disabled() and rules_submit.is_disabled()
    page.get_by_role("button", name="Cancel", exact=True).click()
    start.click()
    page.get_by_role("button", name="Scan rules text", exact=True).click()
    page.wait_for_function("window.rulesMode === 'attachment-rules'")
    assert normal_submit.is_disabled() and rules_submit.is_disabled()
    page.evaluate("window.completeRulesScan()")
    page.get_by_role("heading", name="Edit Sol Ring", exact=True).wait_for()
    guess = page.locator(".comparison-guesses .card-choice").first
    marker = guess.locator(".guess-region")
    marker.wait_for()
    assert guess.get_attribute("aria-description") == "Likely matched region: rules text"
    assert marker.evaluate("box => getComputedStyle(box).borderTopStyle") == "dashed"
    assert marker.evaluate("box => [box.style.left, box.style.top, box.style.width, box.style.height]") == [
        "0%", "56%", "100%", "44%",
    ]
    assert guess.locator("img").evaluate("image => image.naturalWidth === 488 && image.naturalHeight === 680")
    actions = page.locator(".captured-card .comparison-actions")
    for label in ("Adjust edges", "Rotate left and rematch", "Rules text", "Untapped", "Not my card"):
        assert actions.get_by_role("button", name=label, exact=True).is_visible()
    preview = page.locator(".captured-card-preview")
    assert preview.get_attribute("data-part") == "bottom"
    capture = preview.locator("canvas")
    capture.wait_for()
    crop_bounds, preview_bounds = capture.bounding_box(), preview.bounding_box()
    assert abs(crop_bounds["width"] - preview_bounds["width"]) < 1
    fraction = .44
    assert abs(crop_bounds["height"] - fraction * preview_bounds["height"]) < 1
    assert abs(crop_bounds["y"] + crop_bounds["height"] - preview_bounds["y"] - preview_bounds["height"]) < 1
    captured_outline = preview.locator(".guess-region").bounding_box()
    guess_outline = marker.bounding_box()
    guess_image = guess.locator("img").bounding_box()
    assert guess_outline["height"] > 20
    assert abs(guess_outline["height"] / guess_image["height"] - fraction) < .01
    assert abs(captured_outline["height"] / preview_bounds["height"] - fraction) < .02
    assert abs((captured_outline["y"] - preview_bounds["y"]) / preview_bounds["height"] - (1 - fraction)) < .02
    page.close()


def check_bottom_crop_dimensions(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    printing = ROOT / "data/card-images/659ef698-96ea-4fa9-b63c-0da93a2d1e78.jpg"
    page.route("https://**", lambda route: route.abort())
    page.route("https://cards.scryfall.io/**", lambda route: route.fulfill(path=printing))
    open_crop_fixture(page)
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [];
      window.standaloneRulesBox = () => ({partial: 'attachment-rules'});
      const recognize = window.recognizeCardBox;
      window.recognizeCardBox = (frame, box, catalog, ocr, expanded, ...options) =>
        recognize(frame, box, catalog, false, false, ...options);
    }""")
    with Image.open(printing) as source:
        strip = source.crop((0, round(source.height * .56), source.width, source.height))
        compressed = strip.resize((source.width, round(source.width * .48)), Image.Resampling.BILINEAR)
    data = BytesIO()
    compressed.save(data, format="PNG")
    page.locator("#upload").set_input_files({"name": "bottom.png", "mimeType": "image/png", "buffer": data.getvalue()})
    page.locator("#suggestions").get_by_role("button", name="Rules text", exact=True).tap()

    def expect_bottom_match():
        page.get_by_role("heading", name="Best guess: Lightning Greaves", exact=True).wait_for()
        canvas = page.locator('.captured-card-preview[data-part="bottom"] canvas')
        canvas.wait_for()
        ratio = canvas.evaluate("canvas => canvas.height / canvas.width")
        assert abs(ratio - 680 / 488 * .44) < .004, ratio
        outline = page.locator(".comparison-guesses .card-choice").first.locator(".guess-region")
        outline.wait_for()
        assert outline.evaluate("box => [box.style.left, box.style.top, box.style.width, box.style.height]") == [
            "0%", "56%", "100%", "44%",
        ]

    expect_bottom_match()
    page.get_by_role("button", name="Adjust edges", exact=True).tap()
    assert page.locator("#crop-kind").inner_text() == "Half card (bottom)"
    page.get_by_role("button", name="Scan selected card", exact=True).tap()
    expect_bottom_match()
    page.close()


def check_manual_rotation(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    open_crop_fixture(page)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [];
      window.rotationReads = [];
      window.recognizeCardBox = async (_, box, catalog, ocr, expanded, turns) => {
        const name = ['Sol Ring', 'Arcane Signet', 'Island', 'Command Tower'][turns] || 'Forest';
        window.rotationReads.push({ocr, turns, quad: box.quad});
        return {name, cropTurns: turns, candidates: [{name, score: .98}]};
      };
    }""")
    page.locator("#upload").set_input_files(photo())
    page.get_by_role("button", name="Add card manually", exact=True).click()
    clockwise = page.get_by_role("button", name="Rotate right", exact=True)
    counterclockwise = page.get_by_role("button", name="Rotate left", exact=True)
    layer = page.get_by_role("group", name="Card corners")
    viewport = page.locator("#manual-crop-viewport")
    handles = layer.get_by_role("button")
    guesses = page.locator("#crop-guesses")
    angle = "layer => layer.style.getPropertyValue('--source-angle')"

    def expect_guess(name):
        expect(guesses.locator("li").first).to_have_attribute("title", name)

    def positions():
        return handles.evaluate_all(
            "handles => handles.map(handle => [parseFloat(handle.style.left) / 100, parseFloat(handle.style.top) / 100])")

    def assert_points(actual, expected):
        for (x, y), (wanted_x, wanted_y) in zip(sorted(actual), sorted(expected), strict=True):
            assert abs(x - wanted_x) < .0002 and abs(y - wanted_y) < .0002

    expect_guess("Forest")
    caption = guesses.bounding_box()
    frame = viewport.bounding_box()
    assert caption["y"] + caption["height"] <= frame["y"]
    handles.first.press("Shift+ArrowRight")
    original = positions()
    counterclockwise.tap()
    assert layer.evaluate(angle) == "270deg"
    assert_points(positions(), [(y, 1 - x) for x, y in original])
    assert handles.nth(3).get_attribute("aria-pressed") == "true"
    expect_guess("Command Tower")

    clockwise.press("Enter")
    assert layer.evaluate(angle) == "0deg"
    assert_points(positions(), original)
    expect_guess("Sol Ring")
    page.get_by_role("button", name="Zoom in", exact=True).tap()
    zoom = viewport.evaluate("view => view.style.getPropertyValue('--crop-zoom')")
    for turn in (90, 180, 270, 0):
        clockwise.click()
        assert layer.evaluate(angle) == f"{turn}deg"
        assert viewport.evaluate("view => view.style.getPropertyValue('--crop-zoom')") == zoom
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    assert_points(positions(), original)

    clockwise.tap()
    assert layer.evaluate(angle) == "90deg"
    assert_points(positions(), [(1 - y, x) for x, y in original])
    expect_guess("Arcane Signet")
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.get_by_role("heading", name="Edit Arcane Signet", exact=True).wait_for()
    last_scan = "window.rotationReads.filter(item => item.ocr).at(-1)"
    submitted = page.evaluate(last_scan)
    assert submitted["turns"] == 1
    assert_points(submitted["quad"], original)

    adjust = page.get_by_role("button", name="Adjust edges", exact=True)
    adjust.click()
    assert layer.evaluate(angle) == "90deg"
    counterclockwise.tap()
    expect_guess("Sol Ring")
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.wait_for_function("document.activeElement === document.querySelector('#reviewed h4')")
    assert page.evaluate(last_scan)["turns"] == 0
    page.get_by_role("button", name="Open Sol Ring from scan", exact=True).click()
    adjust.click()
    assert layer.evaluate(angle) == "0deg"
    assert_points(positions(), original)
    page.close()


def check_sideways_print(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    use_cached_ocr(page)
    open_crop_fixture(page)
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [];
      const match = window.matchCard;
      window.matchCard = async (image, catalog, ocr, ...args) => {
        if (ocr && image.width === 360 && image.height === 504) {
          window.sidewaysRead = {ocr, width: image.width, height: image.height};
        }
        return match(image, catalog, ocr, ...args);
      };
    }""")
    with Image.open(ROOT / "data/card-images/fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg") as original:
        sideways = original.convert("RGB").resize((197, 275)).transpose(Image.Transpose.ROTATE_270)
    frame = Image.new("RGB", (800, 500), "#ddd4be")
    frame.paste(sideways, (262, 151))
    data = BytesIO()
    frame.save(data, format="PNG")
    upload = page.locator("#upload")
    upload.set_input_files({"name": "sideways.png", "mimeType": "image/png", "buffer": data.getvalue()})
    start = page.get_by_role("button", name="Add card manually", exact=True)
    start.click()
    layer = page.get_by_role("group", name="Card corners")
    layer.scroll_into_view_if_needed()
    for handle, corner in zip(layer.get_by_role("button").all(),
                              [(262/800, 151/500), (537/800, 151/500), (537/800, 348/500), (262/800, 348/500)],
                              strict=True):
        move_handle(page, layer, handle, corner)
    page.get_by_role("button", name="Rotate left", exact=True).tap()
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    heading = page.get_by_role("heading", name="Edit Sol Ring", exact=True)
    heading.wait_for(timeout=15000)
    assert page.evaluate("window.sidewaysRead") == {"ocr": True, "width": 360, "height": 504}
    upload.set_input_files(photo())
    start.click()
    assert layer.evaluate("layer => layer.style.getPropertyValue('--source-angle')") == "0deg"
    page.close()


def check_corner_loupe(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    open_crop_fixture(page)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.1, .24, .23, .53]];
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async () => ({name: 'Sol Ring', candidates: []});
    }""")
    page.locator("#upload").set_input_files(photo())
    page.get_by_role("button", name="Open Sol Ring from scan", exact=True).click()
    adjust = page.get_by_role("button", name="Adjust edges", exact=True)
    adjust.click()
    layer = page.get_by_role("group", name="Card corners")
    layer.scroll_into_view_if_needed()
    view = page.locator("#manual-crop-viewport")
    loupe = page.locator("#crop-corner-loupe")
    lens = loupe.locator("canvas")
    first = layer.get_by_role("button", name="Top left corner")
    handle = first.bounding_box()
    x, y = handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2

    def sample(offset_x=0, offset_y=0):
        return lens.evaluate("""(canvas, [dx, dy]) => {
          const x = Math.round(canvas.width / 2 + dx), y = Math.round(canvas.height / 2 + dy);
          return Array.from(canvas.getContext('2d').getImageData(x, y, 1, 1).data.slice(0, 3));
        }""", [offset_x, offset_y])

    frame = view.bounding_box()
    touch = page.context.new_cdp_session(page)
    touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    loupe.wait_for()
    glass = loupe.bounding_box()
    assert glass["x"] >= frame["x"] and glass["y"] >= frame["y"]
    assert glass["x"] + glass["width"] <= frame["x"] + frame["width"]
    assert glass["y"] + glass["height"] <= frame["y"] + frame["height"]
    assert glass["x"] > x + 12
    assert loupe.evaluate("lens => getComputedStyle(lens).pointerEvents") == "none"
    assert sample(-16, 0) == [221, 212, 190]
    assert sample(16, 0) == [40, 76, 168]
    touch.send("Input.dispatchTouchEvent", {
        "type": "touchMove", "touchPoints": [{"x": x + .07 * frame["width"], "y": y}],
    })
    assert sample() == [40, 76, 168]
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    assert loupe.is_hidden()

    x = frame["x"] + .8 * frame["width"]
    y = frame["y"] + .2 * frame["height"]
    page.mouse.move(x, y)
    page.mouse.down()
    loupe.wait_for()
    before = first.evaluate("handle => parseFloat(handle.style.left)")
    page.mouse.move(x - 28, y)
    assert first.evaluate("handle => parseFloat(handle.style.left)") < before
    assert sample() == [40, 76, 168]
    page.mouse.up()
    assert loupe.is_hidden()

    cancel = page.get_by_role("button", name="Cancel", exact=True)
    cancel.click()
    adjust.click()
    # Exercise keyboard navigation on the reopened crop after the pointer checks.
    page.get_by_role("button", name="Rotate right", exact=True).press("Enter")
    assert layer.evaluate("element => element.style.getPropertyValue('--source-angle')") == "90deg"
    page.get_by_role("button", name="Zoom in", exact=True).press("Enter")
    view.scroll_into_view_if_needed()
    layer.get_by_role("button", name="Top right corner", exact=True).press("Enter")
    loupe.wait_for()
    assert sample(0, -16) == [221, 212, 190]
    assert sample(0, 16) == [40, 76, 168]
    cancel.click()
    assert loupe.is_hidden()
    page.close()


def check_pending_upload(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    open_crop_fixture(page)
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.1, .15, .25, .70], [.6, .15, .25, .70]];
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async (_, box) => box[0] < .5
        ? {name: 'Sol Ring', candidates: []} : {name: '', candidates: []};
    }""")
    page.locator("#upload").set_input_files(photo())
    pending = page.get_by_role("button", name="Review unidentified card 1", exact=True)
    pending.press("Enter")
    page.get_by_role("heading", name="Choose a card", exact=True).wait_for()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.get_by_role("button", name="Not my card", exact=True).tap()
    pending.wait_for(state="hidden")
    assert page.locator("#cards").input_value() == "Sol Ring"
    undo = page.get_by_role("button", name="Undo card dismissal", exact=True)
    undo.wait_for()
    assert page.evaluate("document.activeElement === document.querySelector('#frozen')")
    undo.press("Enter")
    pending.wait_for()
    page.get_by_role("heading", name="Choose a card", exact=True).wait_for()
    undo.wait_for(state="hidden")

    board = page.locator("#cards")
    page.get_by_role("button", name="Edit Sol Ring", exact=True).tap()
    page.get_by_role("button", name="Adjust edges", exact=True).tap()
    page.get_by_role("button", name="Scan selected card", exact=True).tap()
    page.wait_for_function("""() => {
      const heading = document.querySelector('#suggestions h3');
      return heading?.textContent === 'Choose a card' && document.activeElement === heading &&
        Math.abs(heading.getBoundingClientRect().top + heading.offsetHeight / 2 - innerHeight / 2) < 8;
    }""")
    page.get_by_role("button", name="Edit Sol Ring", exact=True).tap()
    page.get_by_role("button", name="Increase quantity").tap()
    page.get_by_label("Counter type", exact=True).fill("Energy")
    page.get_by_label("Counter count", exact=True).fill("2")
    page.get_by_role("button", name="Add counter", exact=True).tap()
    board.fill(board.input_value() + "\nIsland")
    page.get_by_role("button", name="Remove Sol Ring", exact=True).tap()
    assert board.input_value() == "Island"
    undo.tap()
    page.get_by_role("button", name="Edit Sol Ring", exact=True).wait_for()
    assert board.input_value().splitlines() == ["Island", "2 × Sol Ring"]
    assert page.get_by_label("Quantity", exact=True).input_value() == "2"
    assert page.get_by_label("Energy counter count", exact=True).input_value() == "2"
    assert pending.is_visible()

    page.get_by_role("button", name="Remove Sol Ring", exact=True).tap()
    page.locator("#upload").set_input_files(photo())
    page.get_by_role("button", name="Edit Sol Ring", exact=True).wait_for()
    assert undo.is_hidden()
    page.close()


def check_guess_review_scroll(browser):
    for width, height, choices in ((320, 568, 5), (390, 844, 2), (1280, 800, 2)):
        mobile = width < 500
        page = browser.new_page(viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile)
        page.route("https://**", lambda route: route.abort())
        preview_image = photo()["buffer"]
        page.route("https://cards.scryfall.io/**", lambda route: route.fulfill(content_type="image/png", body=preview_image))
        open_crop_fixture(page)
        page.evaluate("""choices => {
          window.detectCardBoxes = async () => [[.1, .15, .25, .70], [.60, .15, .25, .70]];
          window.splitVisibleCards = async (_, box) => [box];
          window.recognizeCardBox = async (_, box) => ({name: '', candidates: box[0] < .5
            ? [{name: 'Sol Ring', score: .92}]
            : ['Island', 'Forest', 'Plains', 'Swamp', 'Mountain'].slice(0, choices)
              .map((name, i) => ({name, score: .88 - .01 * i}))});
        }""", choices)
        page.locator("#upload").set_input_files(photo())
        guesses = page.locator(".comparison-guesses")
        first = guesses.get_by_role("button", name="Sol Ring", exact=True)
        preview = first.locator("img")
        preview.wait_for()
        reference = preview.get_attribute("src")
        first.evaluate("button => button.scrollIntoView({block: 'start'})")
        page.evaluate("scrollBy(0, -120)")
        if mobile:
            first.tap()
        else:
            first.press("Enter")
        next_heading = page.get_by_role("heading", name="Best guess: Island", exact=True)
        next_heading.wait_for()
        assert next_heading.evaluate("heading => document.activeElement === heading")
        notice = page.locator("#scan-match")
        assert notice.locator("p").inner_text() == "Confirmed Sol Ring. Moved to the next card."
        assert notice.locator("img").get_attribute("src") == reference
        page.wait_for_function("""() => {
          const crop = document.querySelector('#scan-match canvas');
          const pixel = crop?.getContext('2d').getImageData(crop.width / 2, crop.height / 2, 1, 1).data;
          return pixel?.[2] === 168;
        }""")
        rect = guesses.bounding_box()
        if width == 320:
            assert rect["height"] > height and 0 <= rect["y"] < height / 2
            assert abs(notice.bounding_box()["y"]) < 3
        else:
            assert abs(rect["y"] + rect["height"] / 2 - height / 2) < 3
        guesses.get_by_role("button", name="Island", exact=True).click()
        reviewed = page.get_by_role("heading", name="Reviewed cards", exact=True)
        assert reviewed.evaluate("heading => document.activeElement === heading")
        assert 0 <= reviewed.bounding_box()["y"] < height
        assert notice.locator("p").inner_text() == "Confirmed Island. No cards left to review."
        assert page.locator("#pending-scans").is_hidden()
        page.close()


def check_scan_summary(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, accept_downloads=True)
    page.route("https://**", lambda route: route.abort())
    open_crop_fixture(page, developer=True)
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.05, .15, .24, .70], [.38, .15, .24, .70], [.71, .15, .24, .70]];
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async (_, box) => box[0] < .1
        ? {name: 'Sol Ring', candidates: []}
        : {name: '', candidates: box[0] < .5 ? [{name: 'Island', score: .8}] : []};
    }""")
    summary = page.get_by_role("button", name="Download scan summary", exact=True)
    assert summary.is_hidden()
    page.locator("#upload").set_input_files(photo())
    page.get_by_role("button", name="Edit Sol Ring", exact=True).tap()
    page.get_by_role("button", name="Increase quantity").tap()
    unknown = page.get_by_role("button", name="Review unidentified card 2", exact=True)
    unknown.tap()
    page.get_by_role("button", name="Not my card", exact=True).tap()
    undo = page.get_by_role("button", name="Undo card dismissal", exact=True)
    assert undo.is_visible()

    def download(action):
        with page.expect_download() as info:
            action()
        result = info.value
        assert result.suggested_filename == "ityrant-scan-summary.json"
        return json.loads(Path(result.path()).read_text(encoding="utf-8"))

    expected = {
        "selectedSettings": {"detector": "board", "matcher": "standard"},
        "cards": [
            {"name": "Sol Ring", "status": "identified", "quantity": 2, "zone": "battlefield"},
            {"name": "Island", "status": "guess", "quantity": 1, "zone": "battlefield"},
        ],
    }
    assert download(lambda: summary.press("Enter")) == expected
    assert undo.is_visible()
    undo.tap()
    unknown.wait_for()
    expected["cards"].append({"name": None, "status": "unknown", "quantity": 1, "zone": "battlefield"})
    assert download(summary.tap) == expected
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    checks = (check_crop, check_adjust, check_crop_gestures, check_crop_margin_drag, check_rotated_adjust, check_rules_submit,
              check_bottom_crop_dimensions, check_manual_rotation, check_sideways_print, check_corner_loupe,
              check_pending_upload, check_guess_review_scroll, check_scan_summary)
    parser.add_argument("--check", choices=[check.__name__ for check in checks])
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.edge)
        for check in checks:
            if args.check is None or args.check == check.__name__:
                check(browser)
        browser.close()
    print("Manual cropping checks passed.")
