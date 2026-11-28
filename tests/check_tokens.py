"""Replay token lookup, scan review, and board analysis in Edge."""
import argparse
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
TOKEN = "Dwarf Berserker (token)"
TOKEN_PRINT = "142bbbe1-4446-4d80-b82d-0df8ef17eac1"


def check_tokens(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.route("https://cards.scryfall.io/**", lambda route: route.abort())
    page.goto((ROOT / "web/index.html").as_uri())
    lookup = page.get_by_label("Search by card or token name", exact=True)
    result = page.locator("#lookup-result")
    add = page.get_by_role("button", name="Add selected card", exact=True)
    board = page.locator("#cards")

    lookup.fill("Dwarf Berserker")
    page.get_by_text("Dwarf Berserker · creature token", exact=True).wait_for()
    add.click()
    assert board.input_value() == TOKEN
    lookup.fill(TOKEN)
    assert result.inner_text() == "Dwarf Berserker · creature token"
    lookup.fill("Ornithopter")
    add.click()
    assert board.input_value().splitlines() == [TOKEN, "Ornithopter"]

    image = BytesIO()
    Image.new("RGB", (800, 500), "navy").save(image, format="PNG")
    photo = {"name": "token-board.png", "mimeType": "image/png", "buffer": image.getvalue()}
    upload = page.locator("#upload")
    board.fill("")
    page.evaluate("""tokenId => {
      window.detectCardBoxes = async () => [[.12, .14, .25, .70]];
      window.splitVisibleCards = async (_, box) => [box];
      window.recognizeCardBox = async () => ({
        name: 'Dwarf Berserker', tokenId,
        candidates: [{name: 'Dwarf Berserker', tokenId, score: .98}]
      });
    }""", TOKEN_PRINT)
    upload.set_input_files(photo)
    page.get_by_role("button", name=f"Edit {TOKEN}", exact=True).click()
    assert board.input_value() == TOKEN
    page.get_by_role("button", name="Increase quantity", exact=True).click()
    assert board.input_value() == f"2 × {TOKEN}"

    board.fill(f"2 × {TOKEN}\nGaea's Cradle")
    page.get_by_role("button", name="Analyze board", exact=True).click()
    page.get_by_text("Tokens: 2", exact=True).wait_for()
    assert page.get_by_text("Tokens in play: 2 × Dwarf Berserker", exact=True).is_visible()
    assert page.get_by_text("Cards: 1", exact=True).is_visible()
    assert page.get_by_text("Complete combos: 0", exact=True).is_visible()
    assert page.get_by_text("Gaea's Cradle scales with the 2 creature card(s) on this board.", exact=True).is_visible()
    assert page.locator("#card-values li").count() == 1
    assert page.locator("#card-values li a").inner_text() == "Gaea's Cradle"

    board.fill("")
    page.evaluate("window.recognizeCardBox = async () => ({name: '', candidates: []})")
    upload.set_input_files(photo)
    page.get_by_role("heading", name="Choose a card", exact=True).wait_for()
    manual_name = page.get_by_role("combobox", name="Enter another card name", exact=True)
    manual_name.fill("Dwarf Berserker")
    manual_name.press("Enter")
    page.get_by_role("button", name=f"Edit {TOKEN}", exact=True).wait_for()
    assert board.input_value() == TOKEN

    reference = ROOT / ".cache/dwarf-berserker-tkhm-12.png"
    if reference.is_file():
        page.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())
        page.reload()
        upload.set_input_files(reference)
        page.get_by_role("button", name=f"Edit {TOKEN}", exact=True).wait_for()
        assert board.input_value() == TOKEN
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.edge)
        check_tokens(browser)
        browser.close()
    print("Token checks passed.")
