"""Replay adding cards across two Chain Scan camera sessions in Edge."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def check_chain_scan(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.goto((ROOT / "web/index.html").as_uri())
    page.evaluate("""() => {
      const classify = ([red, green, blue]) =>
        red > green && red > blue ? 'Sol Ring' : green > blue ? 'Arcane Signet' : 'Command Tower';
      window.chainColor = 'red';
      window.previewScans = 0;
      window.detectCardBoxes = async (_, options) => {
        if (options?.current) window.previewScans++;
        return [[.34, .16, .32, .67]];
      };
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
      navigator.mediaDevices.getUserMedia = async () => {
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
    assert page.get_by_label("Quantity", exact=True).input_value() == "2"
    assert page.get_by_label("Energy counter count", exact=True).input_value() == "3"

    mass.click()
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
    assert dialog.get_by_role("radio", name="Chain Scan", exact=True).is_checked()
    capture("red", "Sol Ring", 1)
    done.click()
    dialog.wait_for(state="hidden")
    pending = page.get_by_role("button", name="Review scan 1", exact=True)
    pending.click()
    page.get_by_role("heading", name="Choose a card", exact=True).wait_for()
    assert board.input_value() == "Arcane Signet"
    page.get_by_role("combobox", name="Enter another card name", exact=True).fill("Island")
    page.get_by_role("button", name="Use typed name", exact=True).click()
    assert board.input_value().splitlines() == ["Arcane Signet", "Island"]
    assert pending.is_hidden()

    page.evaluate("""() => {
      window.chainColor = 'blue';
      window.motionRequests = 0;
      Object.defineProperty(window, 'DeviceMotionEvent', {configurable: true, value: {
        requestPermission: async () => { window.motionRequests++; return 'granted'; }
      }});
      window.recognizeCardBox = async image => {
        const color = image.getContext('2d').getImageData(image.width / 2, image.height / 2, 1, 1).data;
        const name = color[2] > color[0] ? 'Command Tower' : 'Sol Ring';
        return {name, candidates: [{name, score: .99}]};
      };
    }""")
    chain.click()
    dialog.get_by_text("Auto Chain Scan", exact=True).click()
    start_auto = dialog.get_by_role("button", name="Start Auto Chain Scan", exact=True)
    stop_auto = dialog.get_by_role("button", name="Stop Auto Chain Scan", exact=True)
    start_auto.click()
    page.wait_for_function("window.motionRequests === 1")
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
    page.get_by_role("button", name="Edit Sol Ring", exact=True).wait_for()
    assert board.input_value().splitlines() == ["Arcane Signet", "Island", "Command Tower", "Sol Ring"]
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
