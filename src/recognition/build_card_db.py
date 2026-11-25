"""Download a small Commander card sample and build a JSON dHash database."""

import gzip
import json
import time
from pathlib import Path

import requests
from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
CARD_DATA = ROOT / "data" / "scryfall-oracle-cards.jsonl.gz"
IMAGE_DIR = ROOT / "data" / "card-images"
OUTPUT = Path(__file__).with_name("card_hashes.json")
USER_AGENT = "MTGThreatDemo/0.1 (educational card recognition; contact: project maintainer)"
MAX_REFERENCE_PRINTS_PER_CARD = 50
MAX_DOWNLOADED_IMAGES = 1900

# A compact, deliberately chosen starter set of Commander staples and combo pieces.
CARD_NAMES = [
    "Sol Ring", "Arcane Signet", "Command Tower", "Rhystic Study",
    "Smothering Tithe", "Cyclonic Rift", "Demonic Tutor", "Vampiric Tutor",
    "The One Ring", "Esper Sentinel", "Ancient Tomb", "Force of Will",
    "Fierce Guardianship", "Thassa's Oracle", "Demonic Consultation",
    "Tainted Pact", "Underworld Breach", "Brain Freeze", "Isochron Scepter",
    "Dramatic Reversal", "Basalt Monolith", "Rings of Brighthearth",
    "Kiki-Jiki, Mirror Breaker", "Splinter Twin", "Exquisite Blood",
    "Sanguine Bond", "Craterhoof Behemoth", "Avenger of Zendikar",
    "Finale of Devastation", "Toxic Deluge", "Counterspell",
    "Lightning Greaves", "Swiftfoot Boots", "Beast Within", "Nature's Lore",
    "Worldly Tutor", "Green Sun's Zenith",
]


def dhash(image, width=9, height=8):
    """Return a horizontal difference hash at the requested bit resolution."""
    pixels = image.convert("L").resize((width, height), Image.Resampling.LANCZOS).tobytes()
    value = 0
    for y in range(height):
        for x in range(width - 1):
            value = (value << 1) | int(pixels[y * width + x] > pixels[y * width + x + 1])
    return f"{value:0{(height * (width - 1) + 3) // 4}x}"


def image_hashes(image):
    """Hash the whole card and its title strip, where the card name is printed."""
    image = image.convert("RGB")
    title_strip = image.crop((0, 0, image.width, max(1, int(image.height * 0.14))))
    return {
        "hash": dhash(image),
        "title_hash": dhash(title_strip, width=17, height=9),
    }


def main():
    wanted = set(CARD_NAMES)
    cards = {}
    with gzip.open(CARD_DATA, "rt", encoding="utf-8") as source:
        for line in source:
            card = json.loads(line)
            image_uri = card.get("image_uris", {}).get("normal") or next(
                (
                    face.get("image_uris", {}).get("normal")
                    for face in card.get("card_faces", [])
                    if face.get("image_uris", {}).get("normal")
                ),
                None,
            )
            if (
                card.get("name") in wanted
                and card.get("legalities", {}).get("commander") == "legal"
                and image_uri
            ):
                cards[card["name"]] = card
                card["_demo_image_uri"] = image_uri
                if len(cards) == len(wanted):
                    break

    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    held_out_ids = set()
    labels_file = ROOT / "data" / "test-labels.json"
    if labels_file.exists():
        for case in json.loads(labels_file.read_text(encoding="utf-8")):
            held_out_ids.add(Path(case["image"]).stem)

    downloaded = sum(
        len(list((ROOT / "data" / folder).glob("*.jpg")))
        for folder in ("card-images", "test-images")
    )
    entries = []
    for name in CARD_NAMES:
        card = cards.get(name)
        if not card:
            continue
        # Fetch distinct printings so the reference set covers more than one artwork.
        time.sleep(0.12)
        response = session.get(
            "https://api.scryfall.com/cards/search",
            params={"q": f'!"{name}" legal:commander', "unique": "prints", "order": "released", "dir": "desc"},
            timeout=30,
        )
        response.raise_for_status()
        page = response.json()
        candidates = [card] + page.get("data", [])
        used_ids = set()
        while True:
            for printing in candidates:
                if (
                    len(used_ids) >= MAX_REFERENCE_PRINTS_PER_CARD
                    or downloaded >= MAX_DOWNLOADED_IMAGES
                ):
                    break
                printing_id = printing["id"]
                if printing.get("legalities", {}).get("commander") != "legal":
                    continue
                if printing_id in used_ids or printing_id in held_out_ids:
                    continue
                image_uri = printing.get("image_uris", {}).get("normal") or next(
                    (
                        face.get("image_uris", {}).get("normal")
                        for face in printing.get("card_faces", [])
                        if face.get("image_uris", {}).get("normal")
                    ),
                    None,
                )
                if not image_uri:
                    continue
                image_path = IMAGE_DIR / f"{printing_id}.jpg"
                if not image_path.exists():
                    time.sleep(0.12)
                    image_response = session.get(
                        image_uri, headers={"Accept": "image/*"}, timeout=30
                    )
                    image_response.raise_for_status()
                    image_path.write_bytes(image_response.content)
                    downloaded += 1
                with Image.open(image_path) as image:
                    entries.append(
                        {"name": name, "scryfall_id": printing_id, **image_hashes(image)}
                    )
                used_ids.add(printing_id)
            if (
                len(used_ids) >= MAX_REFERENCE_PRINTS_PER_CARD
                or downloaded >= MAX_DOWNLOADED_IMAGES
                or not page.get("has_more")
            ):
                break
            time.sleep(0.12)
            page_response = session.get(page["next_page"], timeout=30)
            page_response.raise_for_status()
            page = page_response.json()
            candidates = page.get("data", [])

    OUTPUT.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    print(
        f"Built {len(entries)} reference hashes; {downloaded} total local images "
        f"including holdout images: {OUTPUT}"
    )


if __name__ == "__main__":
    main()
