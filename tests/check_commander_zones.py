"""Exercise commander suggestions and the graveyard scan destination in Edge."""

import argparse
from io import BytesIO
import json
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
URZA = "Urza, Lord High Artificer"
EMRY = "Emry, Lurker of the Loch"


def new_page(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, accept_downloads=True)
    page.set_default_timeout(8000)
    page.route("https://**", lambda route: route.abort())
    page.add_init_script("""Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
      configurable: true, writable: true, value: async () => { throw new Error('Fixture camera unavailable'); }
    })""")
    page.goto((ROOT / "web/index.html").as_uri())
    return page


def check_commander(browser):
    page = new_page(browser)
    board = page.locator("#cards")
    commander = page.get_by_label("Commander (optional)")
    panel = page.locator("#commander-suggestions")
    board.fill("Island\nSol Ring")
    expect(panel).to_be_empty()
    board.fill(f"{EMRY}\nIsland\nSol Ring\n{URZA}\nEtherium Sculptor\nFabricate")
    expect(panel).to_contain_text(f"Suggested commander: {URZA}")
    expect(panel).to_contain_text("21,208 EDHREC decks")
    expect(panel).to_contain_text("13,800 of those decks")
    page.get_by_role("button", name="Analyze board", exact=True).click()
    results = page.locator("#results")
    expect(results).to_contain_text(f"Commander: {URZA} (inferred)")
    expect(commander).to_have_value("")
    panel.get_by_role("button", name=f"Use {EMRY}", exact=True).tap()
    expect(commander).to_have_value(EMRY)
    expect(results.get_by_role("link", name=EMRY, exact=True)).to_be_visible()
    assert "(inferred)" not in results.inner_text()
    expect(results.get_by_role("link", name=EMRY, exact=True)).to_have_attribute(
        "href", "https://edhrec.com/commanders/emry-lurker-of-the-loch")
    commander.fill("")
    board.fill("Island\nSol Ring\nMountain")
    expect(panel).to_be_empty()
    page.get_by_label("Cards in graveyard, one entry per line").fill(
        "Mirran Spy\nMishra's Bauble\nAether Spellbomb")
    expect(panel).to_be_empty()
    board.fill("Island\nSol Ring")
    expect(panel).to_contain_text(f"Suggested commander: {EMRY}")
    assert "On the battlefield" not in panel.inner_text()
    board.fill("Island\nSol Ring")
    page.locator("#graveyard").fill(URZA)
    expect(panel).to_be_empty()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.close()


def board_fixture():
    image = Image.new("RGB", (1050, 650), "#cfba9c")
    local = json.loads((ROOT / "src/recognition/card_hashes.json").read_text(encoding="utf-8"))
    for x, name in ((75, "Sol Ring"), (550, "Command Tower")):
        ids = sorted(row["scryfall_id"] for row in local if row["name"] == name)
        path = next(path for printing in ids
                    if (path := ROOT / "data/card-images" / f"{printing}.jpg").is_file())
        with Image.open(path) as card:
            image.paste(card.resize((325, 450)), (x, 100))
    data = BytesIO()
    image.save(data, format="JPEG", quality=92)
    return {"name": "fanned-graveyard.jpg", "mimeType": "image/jpeg", "buffer": data.getvalue()}


def check_upload(browser):
    page = new_page(browser)
    battlefield = page.locator("#cards")
    graveyard = page.locator("#graveyard")
    zone = page.get_by_label("Scan into")
    expect(zone).to_have_value("battlefield")
    battlefield.fill("Basalt Monolith")
    graveyard.fill("Rings of Brighthearth")
    zone.select_option("graveyard")
    expect(page.locator("#scan-zone-help")).to_be_visible()
    page.locator("#upload").set_input_files(board_fixture())
    tower = page.get_by_role("button", name="Edit Command Tower · Graveyard", exact=True)
    expect(tower).to_be_visible(timeout=14000)
    scanned = graveyard.input_value().splitlines()
    assert set(scanned) == {"Rings of Brighthearth", "Sol Ring", "Command Tower"}, scanned
    expect(battlefield).to_have_value("Basalt Monolith")

    page.get_by_role("button", name="Edit Sol Ring · Graveyard", exact=True).click()
    page.get_by_role("button", name="Increase quantity", exact=True).click()
    assert "2 × Sol Ring" in graveyard.input_value().splitlines()
    page.get_by_role("button", name="Remove Command Tower · Graveyard", exact=True).click()
    assert "Command Tower" not in graveyard.input_value()
    page.get_by_role("button", name="Undo card dismissal", exact=True).click()
    expect(tower).to_be_visible()
    page.get_by_role("button", name="Export reviewed cards to their zones", exact=True).click()
    assert set(graveyard.input_value().splitlines()) == {"Rings of Brighthearth", "2 × Sol Ring", "Command Tower"}
    with page.expect_download() as pending:
        page.get_by_role("button", name="Download scan summary", exact=True).click()
    summary = json.loads(pending.value.path().read_text(encoding="utf-8"))
    assert {(row["name"], row["quantity"], row["zone"]) for row in summary["cards"]} == {
        ("Sol Ring", 2, "graveyard"), ("Command Tower", 1, "graveyard"),
    }
    page.get_by_role("button", name="Analyze board", exact=True).click()
    results = page.locator("#results")
    expect(results).to_contain_text("Cards: 1")
    expect(results).to_contain_text("Graveyard cards: 4")
    expect(results).to_contain_text("Complete combos: 0")
    expect(battlefield).to_have_value("Basalt Monolith")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.close()


def check_chain(browser):
    page = new_page(browser)
    page.get_by_text("Other scan tools", exact=True).click()
    page.evaluate("""() => {
      window.detectCardBoxes = async () => [[.34,.16,.32,.67]];
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async () => {
        const name = window.fixtureName || 'Counterspell';
        return {name, candidates: [{name, score: .99}]};
      };
      navigator.mediaDevices.getUserMedia = async () => {
        const frame = document.createElement('canvas');
        frame.width = 800;
        frame.height = 500;
        const stream = frame.captureStream(15);
        const [track] = stream.getVideoTracks();
        const ctx = frame.getContext('2d');
        function draw() {
          if (track.readyState === 'ended') return;
          ctx.fillStyle = 'blue';
          ctx.fillRect(0, 0, 800, 500);
          requestAnimationFrame(draw);
        }
        draw();
        return stream;
      };
    }""")
    page.locator("#cards").fill("Island")
    zone = page.get_by_label("Scan into")
    zone.select_option("graveyard")
    camera = page.get_by_role("dialog", name="Live camera", exact=True)
    for button, card in (("Chain Scan", "Counterspell"), ("Continue Chain Scan", "Fabricate")):
        page.evaluate("name => {window.fixtureName = name;}", card)
        page.get_by_role("button", name=button, exact=True).click()
        capture = camera.get_by_role("button", name="Capture card", exact=True)
        expect(capture).to_be_enabled()
        capture.click()
        done = camera.get_by_role("button", name="Done", exact=True)
        expect(done).to_be_enabled()
        done.click()
        expect(page.get_by_role("button", name=f"Edit {card} · Graveyard", exact=True)).to_be_visible()
        zone.select_option("battlefield")
    expect(page.locator("#cards")).to_have_value("Island")
    expect(page.locator("#graveyard")).to_have_value("Counterspell\nFabricate")
    page.close()


def main():
    checks = {"commander": check_commander, "upload": check_upload, "chain": check_chain}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=checks, required=True)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        checks[args.check](browser)
        browser.close()
    print(f"{args.check} fixture passed.", flush=True)


if __name__ == "__main__":
    main()
