"""Recognize a card image by nearest perceptual hash, then print its threat score."""

import argparse
import json
from pathlib import Path

from PIL import Image

from build_card_db import image_hashes


HASH_DB = Path(__file__).with_name("card_hashes.json")


def identify(image_path, database_path=HASH_DB, max_distance=20):
    with Path(database_path).open("r", encoding="utf-8") as source:
        entries = json.load(source)
    with Image.open(image_path) as image:
        query = image_hashes(image)
    ranked = []
    for entry in entries:
        full_distance = (int(query["hash"], 16) ^ int(entry["hash"], 16)).bit_count()
        title_distance = (
            int(query["title_hash"], 16) ^ int(entry["title_hash"], 16)
        ).bit_count()
        ranked.append((title_distance + full_distance, full_distance, title_distance, entry["name"]))
    ranked.sort()
    if not ranked or (ranked[0][1] > max_distance and ranked[0][2] > 42):
        raise LookupError(
            f"No confident match (closest hash distance: {ranked[0][1] if ranked else 'none'})."
        )
    return {"name": ranked[0][3], "hash_distance": ranked[0][1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Path to a card photo or image")
    args = parser.parse_args()
    match = identify(args.image)

    # Import from the sibling source tree when invoked as a script.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scoring"))
    from scorer import score_card

    result = score_card(match["name"])
    print(f"Card: {match['name']}")
    print(f"Threat score: {result['score']}/10")
    print(f"Reason: {result['reason']}")
    print(f"Hash distance: {match['hash_distance']}/64")


if __name__ == "__main__":
    main()
