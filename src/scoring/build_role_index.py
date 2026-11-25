"""Create the role index from the locally built Commander card catalog."""

import json
from pathlib import Path

from roles import tag_oracle_text


ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "data" / "card_catalog.json"
OUTPUT = ROOT / "data" / "role_index.json"


def main():
    cards = json.loads(CATALOG.read_text(encoding="utf-8"))
    roles = {card["name"]: tag_oracle_text(card.get("oracle_text", "")) for card in cards}
    OUTPUT.write_text(json.dumps(roles, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Tagged {len(roles):,} Commander-legal cards: {OUTPUT}")


if __name__ == "__main__":
    main()
