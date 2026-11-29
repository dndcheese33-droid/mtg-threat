"""Replay a labeled six-card board through the local black-border preview."""

from io import BytesIO
import json
from pathlib import Path
from threading import Thread

from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright

from serve import make_server


ROOT = Path(__file__).resolve().parent.parent
CARDS = ("Avenger of Zendikar", "Craterhoof Behemoth", "Sol Ring", "Arcane Signet", "Command Tower", "Ancient Tomb")


def board_photo():
    photo = Image.new("RGB", (960, 720), "#758d78")
    draw = ImageDraw.Draw(photo)
    draw.rectangle((700, 40, 808, 190), fill="#1a1a1a")
    draw.rectangle((825, 40, 933, 190), fill="#202020")
    draw.rectangle((837, 83, 900, 103), fill="#646464")
    draw.rectangle((700, 270, 808, 420), fill="#e9e6d5")
    draw.rectangle((708, 280, 800, 410), fill="#a46844")
    draw.rectangle((700, 485, 808, 541), fill="#222222")
    draw.rectangle((704, 485, 804, 537), fill="#d1cfbd")
    draw.rectangle((825, 270, 933, 420), outline="#222222")
    for y in range(505, 532, 8):
        draw.line((710, y, 797, y), fill="#292929", width=2)
    seed = json.loads((ROOT / "src/recognition/art_seed.json").read_bytes())
    for i, name in enumerate(CARDS):
        path = next(path for printing, card, *_ in seed if card == name
                    and (path := ROOT / "data/card-images" / f"{printing}.jpg").is_file())
        with Image.open(path) as source:
            # Control the outer border independently of the printing used for matching.
            face = source.convert("RGB").resize((108, 151))
        border = ImageDraw.Draw(face)
        border.rectangle((0, 0, face.width - 1, face.height - 1), outline="#131313", width=4)
        card = face.convert("RGBA")
        if i == 0:
            card = card.rotate(12, expand=True, resample=Image.Resampling.BICUBIC)
        x = (160, 420)[i % 2]
        y = (40, 275, 510)[i // 2]
        photo.paste(card, (x, y), card)
    output = BytesIO()
    photo.save(output, "JPEG", quality=94)
    return output.getvalue()


def main():
    with make_server(0) as server, sync_playwright() as playwright:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch(channel="msedge")
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.route("https://**", lambda route: route.abort())
            url = f"http://127.0.0.1:{server.server_port}"
            page.goto(url)
            expect(page).to_have_title("iTyrant · " + page.locator(".site-version").inner_text())
            assert page.evaluate("detectBlackBorderBoxes === detectBoardPhotoBoxes")
            assert page.evaluate("detectCardBoxes !== detectBlackBorderBoxes")
            assert "Trained black border" in page.title()
            assert page.evaluate("BlackBorderModel.tree.length > 1")
            page.locator("#upload").set_input_files({
                "name": "black-border-board.jpg", "mimeType": "image/jpeg", "buffer": board_photo(),
            })
            expect(page.locator("#status")).to_contain_text("6 cards found", timeout=45000)
            with page.expect_download() as download:
                page.locator("#download-scan-summary").click()
            result = json.loads(download.value.path().read_bytes())
            assert result["selectedSettings"] == {"detector": "black-border-trained", "matcher": "section-galleries"}
            assert sorted(card["name"] or "" for card in result["cards"]) == sorted(CARDS), result
            print(f"{len(result['cards'])} outlines, {sum(card['status'] == 'identified' for card in result['cards'])} automatic names.")
            page.goto(f"{url}/index.html")
            assert page.evaluate("typeof detectBlackBorderBoxes === 'undefined'")
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
