"""Export the local Commander catalog's rules for the browser OCR fallback."""

import gzip
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "data/card_catalog.json"
ORACLE_CARDS = ROOT / "data/scryfall-oracle-cards.jsonl.gz"
OUTPUT = ROOT / "web/data/oracle_rules.js"


def export_oracle_rules(cards):
    catalog = {card["name"]: card for card in cards}
    faces = {}
    with gzip.open(ORACLE_CARDS, "rt", encoding="utf-8") as source:
        for line in source:
            card = json.loads(line)
            if card["name"] not in catalog or card.get("legalities", {}).get("commander") != "legal":
                continue
            # Separate faces keep a back face's rules with its actual type line.
            rows = {(card["name"], face["oracle_text"], face.get("type_line", ""))
                    for face in (card.get("card_faces") or (card,)) if face.get("oracle_text")}
            if rows:
                faces.setdefault(card["name"], set()).update(rows)
    rows = sorted(row for card in catalog.values() if card.get("oracle_text")
                  for row in faces.get(card["name"], {(card["name"], card["oracle_text"], "")}))
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    asset = f"window.MTG_ORACLE_RULES = {payload};\n"
    if len(asset.encode("utf-8")) >= 20_000_000:
        raise ValueError("Oracle rules exceed the static asset size limit")
    OUTPUT.write_text(asset, encoding="utf-8", newline="\n")
    print(f"Exported {len(rows):,} Oracle rules faces from {len({row[0] for row in rows}):,} names")


if __name__ == "__main__":
    export_oracle_rules(json.loads(CATALOG.read_text(encoding="utf-8")))
