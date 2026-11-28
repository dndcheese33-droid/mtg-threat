"""Replay Chain Scan camera sessions and scan review in Edge."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright
from check_manual_crop import move_handle


ROOT = Path(__file__).resolve().parents[1]


def check_chain_scan(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.goto((ROOT / "web/index.html").as_uri())
    page.get_by_text("Other scan tools", exact=True).click()
    page.evaluate("""() => {
      const classify = ([red, green, blue]) =>
        red > green && red > blue ? 'Sol Ring' : green > blue ? 'Arcane Signet' : 'Command Tower';
      window.chainColor = 'red';
      window.previewScans = 0;
      window.detectCardBoxes = async (_, options) => {
        if (options?.current) window.previewScans++;
        return [[.34, .16, .32, .67]];
      };
      window.detectBoardPhotoBoxes = (...args) => window.detectCardBoxes(...args);
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async image => {
        const name = classify(image.getContext('2d').getImageData(image.width / 2, image.height / 2, 1, 1).data);
        return {name, candidates: [{name, score: .99}]};
      };
      window.shownChainCard = () => {
        const video = document.querySelector('#video');
        if (video.readyState < 2) return '';
        const sample = document.createElement('canvas');
        sample.width = sample.height = 1;
        const ctx = sample.getContext('2d');
        ctx.drawImage(video, 0, 0, 1, 1);
        return classify(ctx.getImageData(0, 0, 1, 1).data);
      };
      window.chainTracks = [];
      window.cameraRequests = [];
      navigator.mediaDevices.getUserMedia = async () => {
        window.cameraRequests.push('camera');
        const frame = document.createElement('canvas');
        frame.width = 800;
        frame.height = 500;
        const ctx = frame.getContext('2d');
        const stream = frame.captureStream(15);
        const [track] = stream.getVideoTracks();
        window.chainTracks.push(track);
        function draw() {
          if (track.readyState === 'ended') return;
          ctx.fillStyle = window.chainColor;
          ctx.fillRect(0, 0, frame.width, frame.height);
          if (window.markAutoFrame && window.chainColor === 'red') {
            ctx.fillStyle = 'white';
            ctx.fillRect(380, 90, 40, 38);
          }
          requestAnimationFrame(draw);
        }
        draw();
        return stream;
      };
    }""")
    dialog = page.get_by_role("dialog", name="Live camera", exact=True)
    shutter = dialog.get_by_role("button", name="Capture card", exact=True)
    done = dialog.get_by_role("button", name="Done", exact=True)
    mass = page.get_by_role("button", name="Mass Scan", exact=True)
    chain = page.get_by_role("button", name="Chain Scan", exact=True)
    board = page.locator("#cards")

    def capture(color, name, count):
        page.evaluate("color => { window.chainColor = color; }", color)
        page.wait_for_function("name => window.shownChainCard() === name", arg=name)
        shutter.click()
        unit = "card" if count == 1 else "cards"
        dialog.get_by_text(f"{count} {unit} captured.", exact=False).wait_for()
        assert dialog.is_visible()
        assert page.evaluate("window.chainTracks.at(-1).readyState") == "live"

    mass_box, chain_box = mass.bounding_box(), chain.bounding_box()
    assert mass_box["x"] < chain_box["x"] and abs(mass_box["y"] - chain_box["y"]) < 1
    chain.click()
    assert dialog.get_by_role("radio", name="Chain Scan", exact=True).is_checked()
    assert dialog.get_by_role("radio", name="Auto Chain Scan", exact=True).is_visible()
    assert not dialog.get_by_role("radio", name="Mass Scan", exact=True).is_visible()
    assert done.is_disabled()
    page.wait_for_function("""() => {
      const overlay = document.querySelector('#camera-outlines');
      return overlay.width > 0 &&
        overlay.getContext('2d').getImageData(0, 0, overlay.width, overlay.height).data.some((v, i) => i % 4 === 3 && v);
    }""")
    capture("red", "Sol Ring", 1)
    dialog.get_by_text("Auto Chain Scan", exact=True).click()
    assert dialog.get_by_role("radio", name="Auto Chain Scan", exact=True).is_checked()
    assert dialog.get_by_text("1 card captured.", exact=False).is_visible()
    dialog.get_by_text("Chain Scan", exact=True).click()
    capture("green", "Arcane Signet", 2)
    done.click()
    dialog.wait_for(state="hidden")
    page.wait_for_function("window.chainTracks[0].readyState === 'ended'")
    page.get_by_role("button", name="Edit Arcane Signet", exact=True).wait_for()
    assert board.input_value().splitlines() == ["Sol Ring", "Arcane Signet"]

    page.get_by_role("button", name="Edit Sol Ring", exact=True).click()
    page.get_by_role("heading", name="Edit Sol Ring", exact=True).wait_for()
    page.get_by_role("button", name="Increase quantity", exact=True).click()
    page.get_by_label("Counter type", exact=True).fill("Energy")
    page.get_by_label("Counter count", exact=True).fill("3")
    page.get_by_role("button", name="Add counter", exact=True).click()
    board.fill("2 × Sol Ring\nArcane Signet\nIsland")
    page.get_by_role("button", name="Continue Chain Scan", exact=True).click()
    capture("blue", "Command Tower", 1)
    done.click()
    dialog.wait_for(state="hidden")
    page.wait_for_function("window.chainTracks[1].readyState === 'ended'")
    page.get_by_role("button", name="Edit Command Tower", exact=True).wait_for()
    assert board.input_value().splitlines() == ["2 × Sol Ring", "Arcane Signet", "Island", "Command Tower"]
    page.get_by_role("button", name="Edit Sol Ring", exact=True).click()
    page.get_by_role("heading", name="Edit Sol Ring", exact=True).wait_for()
    assert page.get_by_label("Quantity", exact=True).input_value() == "2"
    assert page.get_by_label("Energy counter count", exact=True).input_value() == "3"

    page.evaluate("""() => {
      window.cameraRequests = [];
      Object.defineProperty(window, 'DeviceMotionEvent', {configurable: true, value: {
        requestPermission() {
          window.cameraRequests.push(navigator.userActivation.isActive ? 'motion' : 'motion without gesture');
          return new Promise(resolve => { window.finishMotionPermission = resolve; });
        }
      }});
    }""")
    mass.click()
    assert page.evaluate("window.cameraRequests") == ["camera"]
    assert dialog.get_by_role("radio", name="Mass Scan", exact=True).is_checked()
    assert dialog.get_by_role("radio", name="Auto Mass Scan", exact=True).is_visible()
    assert not dialog.get_by_role("radio", name="Chain Scan", exact=True).is_visible()
    page.evaluate("window.chainColor = 'green'")
    page.wait_for_function("window.shownChainCard() === 'Arcane Signet'")
    dialog.get_by_role("button", name="Take photo", exact=True).click()
    dialog.wait_for(state="hidden")
    page.get_by_role("button", name="Edit Arcane Signet", exact=True).wait_for()
    assert board.input_value() == "Arcane Signet"

    page.evaluate("window.recognizeCardBox = async () => ({name: '', candidates: []})")
    page.get_by_role("button", name="Continue Chain Scan", exact=True).click()
    assert page.evaluate("window.cameraRequests.slice(-2)") == ["motion", "camera"]
    page.evaluate("window.finishMotionPermission('denied')")
    assert dialog.get_by_role("radio", name="Chain Scan", exact=True).is_checked()
    capture("red", "Sol Ring", 1)
    done.click()
    dialog.wait_for(state="hidden")
    pending = page.get_by_role("button", name="Review scan 1", exact=True)
    pending.click()
    page.get_by_role("heading", name="Choose a card", exact=True).wait_for()
    assert board.input_value() == "Arcane Signet"
    manual_name = page.get_by_role("combobox", name="Enter another card name", exact=True)
    manual_name.fill("Island")
    manual_name.press("Enter")
    assert board.input_value().splitlines() == ["Arcane Signet", "Island"]
    assert pending.is_hidden()

    page.evaluate("""() => {
      window.chainColor = 'blue';
      window.cameraRequests = [];
      window.markAutoFrame = true;
      window.detectCardBoxes = async (image, options) => {
        if (options?.current) window.previewScans++;
        const [red, , blue] = image.getContext('2d').getImageData(image.width / 2, image.height / 2, 1, 1).data;
        return red > blue ? [[.34, .56, .32, .23]] : [[.34, .16, .32, .67]];
      };
      window.rulesPasses = 0;
      window.recognizeCardBox = async (image, box, _, ocr) => {
        const color = image.getContext('2d').getImageData(image.width / 2, image.height / 2, 1, 1).data;
        let name = color[2] > color[0] ? 'Command Tower' : '';
        if (box.partial === 'visible-rules') {
          window.rulesPasses++;
          name = 'Lightning Greaves';
        } else if (box[1] < .2 && color[0] > 230 && !name) {
          const marker = image.getContext('2d').getImageData(400, 109, 1, 1).data;
          if (ocr && marker[0] > 230 && marker[1] > 230) window.fullGreaves = true;
          if (window.fullGreaves) name = 'Lightning Greaves';
        }
        return {name, candidates: name ? [{name, score: .99}] : []};
      };
    }""")
    chain.click()
    assert page.evaluate("window.cameraRequests") == ["motion", "camera"]
    page.wait_for_function("document.querySelector('#video').readyState >= 2")
    page.evaluate("window.finishMotionPermission('granted')")
    dialog.get_by_text("Auto Chain Scan", exact=True).click()
    start_auto = dialog.get_by_role("button", name="Start Auto Chain Scan", exact=True)
    stop_auto = dialog.get_by_role("button", name="Stop Auto Chain Scan", exact=True)
    start_auto.click()
    assert page.evaluate("window.cameraRequests") == ["motion", "camera"]
    scans = page.evaluate("""() => {
      const shake = () => {
        const event = new Event('devicemotion');
        Object.defineProperty(event, 'acceleration', {value: {x: 5, y: 0, z: 0}});
        dispatchEvent(event);
      };
      shake();
      window.motionTimer = setInterval(shake, 80);
      return window.previewScans;
    }""")
    page.wait_for_function("count => window.previewScans >= count + 3", arg=scans)
    assert done.is_disabled()
    page.evaluate("clearInterval(window.motionTimer)")
    dialog.get_by_text("1 card captured.", exact=False).wait_for()
    page.wait_for_function("""() => {
      const overlay = document.querySelector('#camera-outlines');
      if (!overlay.width) return false;
      return overlay.getContext('2d').getImageData(overlay.width / 2, overlay.height / 2, 1, 1).data[3] > 0;
    }""")
    scans = page.evaluate("window.previewScans")
    page.wait_for_function("count => window.previewScans >= count + 3", arg=scans)
    assert dialog.get_by_text("1 card captured.", exact=False).is_visible()
    page.evaluate("window.chainColor = 'red'")
    dialog.get_by_text("2 cards captured.", exact=False).wait_for()
    stop_auto.click()
    assert start_auto.is_visible() and dialog.is_visible()
    done.click()
    dialog.wait_for(state="hidden")
    page.get_by_role("button", name="Edit Lightning Greaves", exact=True).wait_for()
    assert board.input_value().splitlines() == ["Arcane Signet", "Island", "Command Tower", "Lightning Greaves"]
    assert page.evaluate("window.rulesPasses") == 1
    assert page.locator("#frozen").evaluate("canvas => [canvas.width, canvas.height]") == [800, 500]

    page.get_by_role("button", name="Adjust edges", exact=True).click()
    zoom_out = page.get_by_role("button", name="Zoom out", exact=True)
    for _ in range(5):
        if zoom_out.get_attribute("aria-disabled") == "true":
            break
        zoom_out.click()
    assert zoom_out.get_attribute("aria-disabled") == "true"
    layer = page.get_by_role("group", name="Card corners")
    layer.scroll_into_view_if_needed()
    move_handle(page, layer, layer.get_by_role("button", name="Top left corner"), (.34, .17))
    move_handle(page, layer, layer.get_by_role("button", name="Top right corner"), (.66, .17))
    page.get_by_role("button", name="Scan selected card", exact=True).click()
    page.wait_for_function("window.fullGreaves === true")
    page.get_by_role("heading", name="Edit Lightning Greaves", exact=True).wait_for()
    assert board.input_value().splitlines()[-1] == "Lightning Greaves"

    page.evaluate("""() => {
      const [tokenName, tokenId] = window.MTG_TOKEN_FACES.find(([name]) => name === 'Dwarf Berserker');
      const names = ['Sol Ring', 'Sol Ring', 'Command Tower', 'Command Tower', tokenName, tokenName,
        'Arcane Signet', 'Arcane Signet', ''];
      const boxes = names.map((_, i) => [(i % 5) * .2 + .02, Math.floor(i / 5) * .45 + .05, .15, .33]);
      boxes[1] = [.024, .054, .15, .33];
      boxes[7] = [.224, .504, .15, .33];
      window.detectCardBoxes = async () => boxes;
      window.orientBoardFrame = (frame, boxes) => ({frame, boxes});
      window.recognizeCardBox = async (_, box) => {
        const name = names[boxes.indexOf(box)];
        return {name, tokenId: name === tokenName ? tokenId : undefined,
          candidates: [{name: name || 'Sol Ring', score: name ? .99 : .8}]};
      };
    }""")
    mass.click()
    dialog.get_by_role("button", name="Take photo", exact=True).click()
    cleanup = page.get_by_role("button", name="Remove duplicate boxes", exact=True)
    cleanup.wait_for()
    signets = page.get_by_role("button", name="Edit Arcane Signet", exact=True)
    signets.nth(1).click()
    page.get_by_role("button", name="Increase quantity", exact=True).click()
    page.get_by_label("Counter type", exact=True).fill("Energy")
    page.get_by_label("Counter count", exact=True).fill("3")
    page.get_by_role("button", name="Add counter", exact=True).click()
    board.fill(board.input_value() + "\nSol Ring\nPlains")
    page.get_by_role("button", name="Edit Sol Ring", exact=True).nth(1).click()
    cleanup.click()
    assert cleanup.is_hidden()
    assert page.get_by_text("Removed 2 duplicate scan entries.", exact=True).is_visible()
    assert board.input_value().splitlines() == [
        "Sol Ring", "Command Tower", "Command Tower", "Dwarf Berserker (token)", "Dwarf Berserker (token)",
        "2 × Arcane Signet", "Sol Ring", "Sol Ring", "Plains",
    ]
    assert page.get_by_role("button", name="Review Sol Ring", exact=True).count() == 0
    page.get_by_role("button", name="Review possible Sol Ring from scan", exact=True).press("Enter")
    assert page.get_by_role("heading", name="Best guess: Sol Ring", exact=True).is_visible()
    assert page.get_by_role("button", name="Edit Sol Ring", exact=True).count() == 1
    signets.click()
    assert page.get_by_label("Quantity", exact=True).input_value() == "2"
    assert page.get_by_label("Energy counter count", exact=True).input_value() == "3"
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.edge)
        check_chain_scan(browser)
        browser.close()
    print("Chain Scan checks passed.")
