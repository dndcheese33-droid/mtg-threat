"""Run the browser UI on a still fixture supplied by a canvas stream."""
import argparse
import base64
import json
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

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
    assert page.locator("#suggestions input").count() == 2
    assert set(page.locator("#cards").input_value().splitlines()) == {"Sol Ring", "Command Tower"}
    page.locator("#scan-board").click()
    page.wait_for_function("!document.querySelector('#scan-board').disabled")
    assert page.locator("#suggestions input").count() == 2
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
    page.wait_for_function("document.querySelectorAll('#suggestions input').length === 2",timeout=45000)
    assert page.locator("#video").is_hidden()
    assert set(page.locator("#cards").input_value().splitlines()) == {"Sol Ring", "Command Tower"}
    print("capture:",page.locator("#status").inner_text(),flush=True)
    page.locator("#resume").click()
    page.wait_for_function("document.querySelector('#status').textContent.startsWith('2 cards found')")
    page.locator("#video").wait_for(state="visible")
    for cards, words in [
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
    closeup.goto((root / "web/index.html").as_uri())
    command_tower = min(root / "data/card-images" / (row["scryfall_id"] + ".jpg")
                        for row in entries if row["name"] == "Command Tower"
                        and (root / "data/card-images" / (row["scryfall_id"] + ".jpg")).exists())
    closeup.locator("#upload").set_input_files(command_tower)
    closeup.get_by_role("button", name="Command Tower", exact=False).click(timeout=20000)
    assert closeup.locator("#cards").input_value() == "Command Tower"

    saved_board = root / ".cache/live_scan/nexigo_highres.png"
    if saved_board.is_file():
        real = edge.new_page()
        real.goto((root / "web/index.html").as_uri())
        real.locator("#upload").set_input_files(saved_board)
        real.wait_for_function("document.querySelectorAll('#suggestions input').length >= 8", timeout=45000)
        real.get_by_role("button", name="Clock of Omens", exact=True).click()
        assert "Clock of Omens" in real.locator("#cards").input_value().splitlines()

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
    upload_page.get_by_role("button", name="Command Tower (95% similarity)").click(timeout=10000)
    assert upload_page.locator("#cards").input_value() == "Command Tower"
    guess_page = edge.new_page()
    guess_page.goto((root / "web/index.html").as_uri())
    guess_page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.1,.1,.2,.5], [.5,.1,.2,.5]];
      window.recognizeCardBox = async (_, box) => box[0] < .3
        ? {name:'', candidates:[{name:'Sol Ring',score:.72},{name:'Arcane Signet',score:.69}]}
        : {name:'Command Tower', candidates:[]};
    }""")
    guess_page.locator("#upload").set_input_files(fixture)
    inputs = guess_page.locator("#suggestions input")
    inputs.first.wait_for()
    assert inputs.first.input_value() == "Sol Ring"
    assert "1 best guess" in guess_page.locator("#status").inner_text()
    guess_page.get_by_role("button", name="Arcane Signet", exact=True).click()
    assert inputs.first.input_value() == "Arcane Signet"
    assert guess_page.locator("#cards").input_value().splitlines() == ["Arcane Signet", "Command Tower"]
    edge.close()
