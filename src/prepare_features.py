"""Build a leakage-aware card feature table and deterministic data splits."""

import csv
import hashlib
import gzip
import json
from pathlib import Path

from scoring.roles import tag_oracle_text


ROOT = Path(__file__).resolve().parents[1]
CARD_DATA = ROOT / "data" / "scryfall-oracle-cards.jsonl.gz"
COMBO_INDEX = ROOT / "data" / "combo_index.json"
FEATURES = ROOT / "data" / "features.csv"
SPLIT_DIR = ROOT / "data" / "splits"
SEED = 4433
ROLE_COLUMNS = (
    "mana engine", "draw engine", "untap/doubler", "blink", "ETB payoff",
    "stax lock", "board-count scaler", "life gain", "lifelink", "life-loss payoff",
)
COLORS = "WUBRG"


def open_cards(path):
    with Path(path).open("rb") as source:
        compressed = source.read(2) == b"\x1f\x8b"
    return gzip.open(path, "rt", encoding="utf-8") if compressed else Path(path).open("r", encoding="utf-8")


def features_for(card):
    text = card.get("oracle_text", "") or ""
    roles = set(tag_oracle_text(text))
    identity = set(card.get("color_identity", []))
    type_line = card.get("type_line", "").casefold()
    result = {
        "mana_value": float(card.get("cmc", 0) or 0),
        "oracle_text_length": float(len(text)),
        "word_count": float(len(text.split())),
    }
    result.update({f"color_{color}": float(color in identity) for color in COLORS})
    for type_name in ("creature", "artifact", "enchantment", "instant", "sorcery", "planeswalker", "land", "battle"):
        result[f"type_{type_name}"] = float(type_name in type_line)
    result.update({f"role_{role}": float(role in roles) for role in ROLE_COLUMNS})
    return result


def main():
    with COMBO_INDEX.open("r", encoding="utf-8") as source:
        combo_names = set(json.load(source).get("by_card", {}))
    if not combo_names:
        raise RuntimeError("Build the full Commander-legal combo index before creating labels")
    rows = []
    with open_cards(CARD_DATA) as source:
        for line in source:
            card = json.loads(line)
            if card.get("legalities", {}).get("commander") != "legal":
                continue
            name = card.get("name")
            if not name:
                continue
            rows.append({"name": name, "label": int(name in combo_names), "label_source": "commander_spellbook", **features_for(card)})

    if not rows:
        raise ValueError("No Commander-legal Scryfall cards were read")
    fields = list(rows[0])
    FEATURES.parent.mkdir(parents=True, exist_ok=True)
    with FEATURES.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    by_label = {0: [], 1: []}
    for row in rows:
        by_label[row["label"]].append(row["name"])
    splits = {"train": [], "dev": [], "final_test": []}
    for label_names in by_label.values():
        label_names.sort(
            key=lambda name: hashlib.sha256(f"{SEED}\0{name}".encode("utf-8")).digest()
        )
        n_train = int(len(label_names) * 0.70)
        n_dev = int(len(label_names) * 0.15)
        splits["train"].extend(label_names[:n_train])
        splits["dev"].extend(label_names[n_train:n_train + n_dev])
        splits["final_test"].extend(label_names[n_train + n_dev:])
    SPLIT_DIR.mkdir(parents=True, exist_ok=True)
    for split_name, names in splits.items():
        (SPLIT_DIR / f"{split_name}.txt").write_text("\n".join(sorted(names)) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows):,} records; labels use Commander Spellbook membership. Seed: {SEED}.")


if __name__ == "__main__":
    main()
