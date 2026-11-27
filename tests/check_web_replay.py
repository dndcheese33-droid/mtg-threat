"""Run the browser UI on a still fixture supplied by a canvas stream."""
import argparse
import base64
import json
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright
from test_web_assets import BFZ_MOUNTAIN_268

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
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
    page.locator("#upload").set_input_files(fixture)
    page.wait_for_function("document.querySelector('#frozen').width === 1050")
    page.wait_for_function("!document.querySelector('#camera').disabled")
    assert page.locator("#reviewed-list li").count() == 2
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
          const stream=tc.captureStream(10);
          setInterval(()=>ctx.putImageData(snapshot,0,0),100);
          return stream;
        };
        const detected=await detectCardBoxes(tc);
        return {boxes:detected.length, names:await Promise.all(detected.map(box=>recognizeCardBox(tc,box,window.MTG_CARD_CATALOG,false)))};
    }""", "data:image/jpeg;base64," + base64.b64encode(fixture.read_bytes()).decode("ascii"))
    assert replay["boxes"] == 2
    assert {result["name"] for result in replay["names"]} == {"Sol Ring", "Command Tower"}, replay
    print("artwork",[(entry["name"],entry["candidates"][0]) for entry in replay["names"]],flush=True)
    page.get_by_role("button",name="Start live scan").click()
    page.wait_for_function("document.querySelector('#status').textContent.startsWith('2 cards found')",timeout=15000)
    page.wait_for_timeout(2000)
    print("live:",page.locator("#status").inner_text(),flush=True)
    page.locator("#capture").click()
    page.wait_for_function("document.querySelectorAll('#reviewed-list li').length === 2",timeout=45000)
    assert page.locator("#video").is_hidden()
    assert set(page.locator("#cards").input_value().splitlines()) == {"Sol Ring", "Command Tower"}
    print("capture:",page.locator("#status").inner_text(),flush=True)
    page.locator("#resume").click()
    page.wait_for_function("document.querySelector('#status').textContent.startsWith('2 cards found')")
    page.locator("#video").wait_for(state="visible")
    for cards, words in [
      ("Null Rod", ["Stax score: 4/10"]),
      ("Null Rod\nMycosynth Lattice", ["Stax score: 10/10", "makes lands artifacts"]),
      ("Karn, the Great Creator\nMycosynth Lattice", ["Stax score: 10/10", "1 complete lock combos"]),
      ("Urza, Lord High Artificer\nDeadeye Navigator\nSol Ring\nArcane Signet", ["Deadeye Navigator can blink Urza","2 artifact","Value/Synergy"]),
      ("Unwinding Clock\nSol Ring\nArcane Signet", ["Unwinding Clock can support Sol Ring","Unwinding Clock can support Arcane Signet"]),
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
    guess_page = edge.new_page(viewport={"width": 390, "height": 844})
    guess_page.goto((root / "web/index.html").as_uri())
    guess_page.route("https://cards.scryfall.io/**", lambda route: route.fulfill(path=fixture))
    guess_page.evaluate("""() => {
      const valid = [.1,.1,.2,.5];
      valid.quad = [[.16,.1],[.3,.17],[.25,.6],[.10,.54]];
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
      const draw = CanvasRenderingContext2D.prototype.rotate;
      window.rematched = [];
      window.angles = [];
      CanvasRenderingContext2D.prototype.rotate = function(angle) {
        if (this.canvas.id === 'frozen') window.angles.push(angle);
        return draw.call(this, angle);
      };
    }""")
    guess_page.locator("#upload").set_input_files(fixture)
    guess_page.get_by_role("heading", name="Best guess: Sol Ring").wait_for()
    assert guess_page.locator("#suggestions input").count() == 1
    assert guess_page.locator("#suggestions img").count() == 2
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
    assert guess_page.evaluate("angles.some(angle => Math.abs(angle) > .05)")
    original_crop = crop.evaluate("canvas => canvas.toDataURL()")
    rotate = guess_page.get_by_role("button", name="Rotate and rematch", exact=True)
    rotate.click()
    guess_page.get_by_role("heading", name="Best guess: Arcane Signet").wait_for()
    assert crop.get_attribute("width") == "504"
    assert crop.get_attribute("height") == "360"
    assert crop.evaluate("canvas => canvas.toDataURL()") != original_crop
    assert guess_page.locator("#reviewed-list li").count() == 0
    rotate.click()
    guess_page.get_by_role("heading", name="Best guess: Sol Ring").wait_for()
    assert crop.get_attribute("width") == "360"
    assert crop.get_attribute("height") == "504"
    assert guess_page.evaluate("window.rematched") == [[504, 360, True], [360, 504, True]]
    guess_page.get_by_role("button", name="Arcane Signet", exact=True).click()
    guess_page.get_by_role("heading", name="Best guess: Command Tower").wait_for()
    guess_page.get_by_role("combobox", name="Enter another card name").fill("Island")
    guess_page.get_by_role("button", name="Use typed name", exact=True).click()
    assert guess_page.locator("#suggestions input").count() == 0
    assert guess_page.locator("#reviewed-list li").count() == 2
    assert guess_page.locator("#cards").input_value().splitlines() == ["Arcane Signet", "Island"]
    guess_page.locator("#cards").fill("Sol Ring")
    guess_page.get_by_role("button", name="Export list to board scan").click()
    assert guess_page.locator("#cards").input_value().splitlines() == ["Arcane Signet", "Island"]
    guess_page.get_by_role("button", name="Edit Island", exact=True).click()
    guess_page.get_by_role("heading", name="Edit Island").wait_for()
    guess_page.get_by_role("button", name="Remove Arcane Signet", exact=True).click()
    assert guess_page.locator("#cards").input_value() == "Island"
    assert guess_page.locator("#reviewed-list li").count() == 1
    assert guess_page.locator("#reviewed-list li button").last.inner_text() == "\u00d7"
    assert not guess_page.locator("#scan").count()
    guess_page.close()
    table = edge.new_page()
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
    edge.close()
