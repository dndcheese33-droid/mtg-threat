"""Fetch a small, separate alternate-printing test set from Scryfall."""

import json
import time
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[2]
HASH_DB = Path(__file__).with_name("card_hashes.json")
TEST_DIR = ROOT / "data" / "test-images"
LABELS = ROOT / "data" / "test-labels.json"
USER_AGENT = "MTGThreatDemo/0.1 (educational card recognition; contact: project maintainer)"
TEST_CARDS = [
    "Sol Ring", "Arcane Signet", "Command Tower", "Rhystic Study",
    "Smothering Tithe", "Cyclonic Rift", "Demonic Tutor", "Esper Sentinel",
    "Counterspell", "Lightning Greaves",
]


def get(session, url, **kwargs):
    time.sleep(0.12)
    response = session.get(url, timeout=30, **kwargs)
    response.raise_for_status()
    return response


def main():
    entries = json.loads(HASH_DB.read_text(encoding="utf-8"))
    by_name = {entry["name"]: entry for entry in entries}
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    labels = []

    for name in TEST_CARDS:
        canonical_id = by_name[name]["scryfall_id"]
        response = get(
            session,
            "https://api.scryfall.com/cards/search",
            params={"q": f'!"{name}" legal:commander', "unique": "prints", "order": "released", "dir": "desc"},
        ).json()
        alternate = next(
            (
                card for card in response.get("data", [])
                if card.get("id") != canonical_id
                and card.get("legalities", {}).get("commander") == "legal"
                and card.get("image_uris", {}).get("normal")
            ),
            None,
        )
        if not alternate:
            continue
        path = TEST_DIR / f"{alternate['id']}.jpg"
        if not path.exists():
            image_response = get(
                session,
                alternate["image_uris"]["normal"],
                headers={"Accept": "image/*"},
            )
            path.write_bytes(image_response.content)
        labels.append({"image": str(path.relative_to(ROOT)), "name": name})

    LABELS.write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(labels)} separate alternate-printing test images in {TEST_DIR}")


if __name__ == "__main__":
    main()
