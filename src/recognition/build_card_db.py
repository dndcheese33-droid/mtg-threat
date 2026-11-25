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

# A compact, deliberately chosen starter set of Commander staples and combo pieces.
CARD_NAMES = [
    "Sol Ring", "Arcane Signet", "Command Tower", "Rhystic Study",
    "Smothering Tithe", "Dockside Extortionist", "Cyclonic Rift",
    "Demonic Tutor", "Vampiric Tutor", "The One Ring", "Esper Sentinel",
    "Ancient Tomb", "Mana Crypt", "Jeweled Lotus", "Force of Will",
    "Fierce Guardianship", "Thassa's Oracle", "Demonic Consultation",
    "Tainted Pact", "Underworld Breach", "Brain Freeze", "Isochron Scepter",
    "Dramatic Reversal", "Basalt Monolith", "Rings of Brighthearth",
    "Kiki-Jiki, Mirror Breaker", "Splinter Twin", "Exquisite Blood",
    "Sanguine Bond", "Craterhoof Behemoth", "Avenger of Zendikar",
    "Finale of Devastation", "Toxic Deluge", "Counterspell",
    "Lightning Greaves", "Swiftfoot Boots", "Beast Within", "Nature's Lore",
    "Worldly Tutor", "Green Sun's Zenith",
]


def dhash(image):
    """Return a 64-bit horizontal difference hash for a card image."""
    pixels = list(image.convert("L").resize((9, 8), Image.Resampling.LANCZOS).getdata())
    value = 0
    for y in range(8):
        for x in range(8):
            value = (value << 1) | int(pixels[y * 9 + x] > pixels[y * 9 + x + 1])
    return f"{value:016x}"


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
            if card.get("name") in wanted and image_uri:
                cards[card["name"]] = card
                card["_demo_image_uri"] = image_uri
                if len(cards) == len(wanted):
                    break

    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "image/*"})
    entries = []
    for name in CARD_NAMES:
        card = cards.get(name)
        if not card:
            continue
        image_path = IMAGE_DIR / f"{card['id']}.jpg"
        if not image_path.exists():
            # Scryfall requests are spaced by at least 100 ms, including across runs.
            if entries:
                time.sleep(0.12)
            response = session.get(card["_demo_image_uri"], timeout=30)
            response.raise_for_status()
            image_path.write_bytes(response.content)
        with Image.open(image_path) as image:
            entries.append({"name": name, "hash": dhash(image)})

    OUTPUT.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    print(f"Built {len(entries)} hashes from {len(entries)} card images: {OUTPUT}")


if __name__ == "__main__":
    main()
