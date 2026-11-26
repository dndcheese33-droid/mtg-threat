"""Index every English paper printing for selected card names without saving images."""
import argparse
import json
import time

import requests

from art_match import INDEX
from build_art_index import HEADERS, extract


def paper_prints(session, name):
    url = "https://api.scryfall.com/cards/search"
    params = {"q": f'!"{name}" lang:en game:paper', "unique": "prints"}
    while url:
        response = session.get(url, params=params, timeout=20)
        time.sleep(.105)
        response.raise_for_status()
        data = response.json()
        yield from data["data"]
        url = data.get("next_page")
        params = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="+")
    args = parser.parse_args()
    with requests.Session() as session, INDEX.open("a", encoding="utf-8", newline="\n") as index:
        session.headers.update(HEADERS)
        failures = 0
        for name in args.names:
            cards = list(paper_prints(session, name))
            for card in cards:
                url = card.get("image_uris", {}).get("normal")
                row = extract((card["id"], card["name"], url)) if url else None
                if row:
                    index.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                else:
                    failures += 1
            print(f"{name}: {len(cards)} English paper printings queried")
        if failures:
            parser.exit(1, f"{failures} images could not be indexed\n")


if __name__ == "__main__":
    main()
