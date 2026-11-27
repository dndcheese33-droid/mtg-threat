"""Export Scryfall full-card URLs for card review without copying images."""
import gzip
import json

from art_match import ROOT
from build_art_index import BULK


def main():
    names = {}
    for path in (ROOT / "data/scryfall-oracle-cards.jsonl.gz", BULK):
        with gzip.open(path, "rt", encoding="utf-8") as source:
            for line in source:
                card = json.loads(line)
                if card.get("legalities", {}).get("commander") != "legal" or card["name"] in names:
                    continue
                face = card.get("image_uris") or next(
                    (face.get("image_uris", {}) for face in card.get("card_faces", []) if face.get("image_uris")), {}
                )
                url = face.get("normal", "")
                if url.startswith("https://cards.scryfall.io/normal/"):
                    names[card["name"]] = url.removeprefix("https://cards.scryfall.io/normal/")
    output = ROOT / "web/data/art_previews.js"
    data = ("window.MTG_CARD_PREVIEWS=" + json.dumps(names, ensure_ascii=False, separators=(",", ":")) + ";\n").encode("utf-8")
    if len(data) >= 20_000_000:
        raise ValueError("Art preview URLs exceed the project file limit")
    output.write_bytes(data)
    print(f"{len(names):,} preview URLs in {len(data):,} bytes")


if __name__ == "__main__":
    main()
