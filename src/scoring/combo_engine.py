"""Look up complete Spellbook combos and board states one or two cards away."""

import json
from collections import Counter
from pathlib import Path


DEFAULT_INDEX = Path(__file__).resolve().parents[2] / "data" / "combo_index.json"


def load_index(index_path=DEFAULT_INDEX):
    with Path(index_path).open("r", encoding="utf-8") as source:
        return json.load(source)


def combos_for_card(card_name, index=None, index_path=DEFAULT_INDEX):
    """Return combo records for a card name, keyed by Spellbook combo ID."""
    index = index if index is not None else load_index(index_path)
    ids = index.get("by_card", {}).get(card_name, [])
    return {combo_id: index.get("combos", {})[combo_id] for combo_id in ids}


def analyze_board(card_names, index=None, index_path=DEFAULT_INDEX, max_missing=2):
    """Return complete combos and combos missing at most ``max_missing`` cards."""
    if max_missing < 0:
        raise ValueError("max_missing must be non-negative")
    index = index if index is not None else load_index(index_path)
    board = Counter(card_names)
    candidate_ids = set()
    for name in board:
        candidate_ids.update(index.get("by_card", {}).get(name, []))

    complete, near = [], []
    for combo_id in sorted(candidate_ids):
        combo = index.get("combos", {}).get(combo_id)
        if combo is None:
            continue
        missing = {
            name: quantity - board[name]
            for name, quantity in combo.get("cards", {}).items()
            if quantity > board[name]
        }
        missing_total = sum(missing.values())
        result = {**combo, "missing": missing, "missing_count": missing_total}
        if missing_total == 0:
            complete.append(result)
        elif missing_total <= max_missing:
            near.append(result)

    return {"complete": complete, "near": near}
