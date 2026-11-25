"""Build the Commander-legal combo-card plus top EDHREC rank name catalog."""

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


def build_catalog(top_n=1000):
    if top_n < 0:
        raise ValueError("top_n must be non-negative")
    with COMBO_INDEX.open("r", encoding="utf-8") as source:
        combo_names = set(json.load(source).get("by_card", {}))

    ranked = []
    with open_text(CARD_DATA) as source:
        for line in source:
            card = json.loads(line)
            if card.get("legalities", {}).get("commander") != "legal":
                continue
            rank = card.get("edhrec_rank")
            if isinstance(rank, int):
                ranked.append((rank, card))

    ranked.sort(key=lambda item: (item[0], item[1].get("name", "")))
    by_name = {}
    for rank, card in ranked[:top_n]:
        by_name[card["name"]] = {
            "name": card["name"],
            "edhrec_rank": rank,
            "combo_piece": card["name"] in combo_names,
            "mana_value": card.get("cmc"),
            "color_identity": card.get("color_identity", []),
            "oracle_text": card.get("oracle_text", ""),
        }
    for name in combo_names:
        by_name.setdefault(name, {"name": name, "edhrec_rank": None, "combo_piece": True, "mana_value": None, "color_identity": [], "oracle_text": ""})
    return sorted(by_name.values(), key=lambda card: (card["edhrec_rank"] is None, card["edhrec_rank"] or 0, card["name"].casefold()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-n", type=int, default=1000)
    args = parser.parse_args()
    catalog = build_catalog(args.top_n)
    OUTPUT.write_text(json.dumps(catalog, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {len(catalog):,} Commander-legal catalog cards to {OUTPUT}")


if __name__ == "__main__":
    main()
