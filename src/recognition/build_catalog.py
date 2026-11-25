"""Build the full Commander-legal Oracle catalog."""

import argparse
import gzip
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CARD_DATA = ROOT / "data" / "scryfall-oracle-cards.jsonl.gz"
COMBO_INDEX = ROOT / "data" / "combo_index.json"
OUTPUT = ROOT / "data" / "card_catalog.json"


def open_text(path):
    with Path(path).open("rb") as source:
        compressed = source.read(2) == b"\x1f\x8b"
    return gzip.open(path, "rt", encoding="utf-8") if compressed else Path(path).open("r", encoding="utf-8")


def build_catalog():
    with COMBO_INDEX.open("r", encoding="utf-8") as source:
        combo_names = set(json.load(source).get("by_card", {}))
    by_name = {}
    with open_text(CARD_DATA) as source:
        for line in source:
            card = json.loads(line)
            if card.get("legalities", {}).get("commander") != "legal":
                continue
            if card.get("layout") in {"token", "double_faced_token", "art_series", "emblem"}:
                continue
            name = card["name"]
            text = card.get("oracle_text")
            if text is None:
                text = "\n".join(face.get("oracle_text", "") for face in card.get("card_faces", []))
            by_name[name] = {
                "name": name,
                "edhrec_rank": card.get("edhrec_rank"),
                "combo_piece": name in combo_names,
                "mana_value": card.get("cmc"),
                "color_identity": card.get("color_identity", []),
                "oracle_text": text,
            }
    return sorted(by_name.values(), key=lambda card: (card["edhrec_rank"] is None, card["edhrec_rank"] or 0, card["name"].casefold()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    catalog = build_catalog()
    OUTPUT.write_text(json.dumps(catalog, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {len(catalog):,} Commander-legal catalog cards to {OUTPUT}")


if __name__ == "__main__":
    main()
