"""Small, explainable Commander threat score driven by Spellbook combo counts."""

import json
from pathlib import Path


DEFAULT_INDEX = Path(__file__).resolve().parents[2] / "data" / "combo_index.json"


def score_card(name, index_path=DEFAULT_INDEX):
    """Return a 1-10 score and a short explanation for a known card name."""
    with Path(index_path).open("r", encoding="utf-8") as source:
        index = json.load(source)
    counts = index.get("combo_counts", {})
    count = counts.get(name, 0)
    # Thresholds make the score deterministic and easy to explain.
    score = 1 + sum(count >= threshold for threshold in (1, 5, 20, 100, 500, 2000, 10000, 50000, 100000))
    return {
        "score": score,
        "combo_count": count,
        "reason": (
            f"Appears in {count:,} Commander Spellbook combo variants."
            if count else "No Commander-legal Spellbook variants are indexed for this card."
        ),
    }
