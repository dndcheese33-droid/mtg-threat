"""Explainable card value and board synergy from public card/game metadata."""
from collections import Counter
from functools import lru_cache
import json
import re
from math import log1p
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINKS = (
    ("blink", "ETB payoff", "can blink", "to retrigger its enters ability"),
    ("untap/doubler", "mana engine", "can support", "by reusing or doubling mana production"),
    ("draw engine", "cost reducer", "supports", "by supplying cards to cast at lower cost"),
)
TOKEN_TYPES = {
    "artifact": ("artifact",), "treasure": ("artifact",), "clue": ("artifact",),
    "food": ("artifact",), "blood": ("artifact",), "map": ("artifact",),
    "powerstone": ("artifact",), "construct": ("artifact", "creature"),
    "creature": ("creature",), "soldier": ("creature",), "goblin": ("creature",),
    "elf": ("creature",), "zombie": ("creature",), "spirit": ("creature",),
}


def token_counts(text):
    counts = Counter()
    for entry in text.split(";"):
        match = re.fullmatch(r"\s*([a-z]+)\s+(\d{1,4})\s*", entry, re.I)
        if match and (types := TOKEN_TYPES.get(match[1].lower())):
            for kind in (*types, "permanent"):
                counts[kind] += int(match[2])
    return counts


ENGINE_ROLES = {"mana engine", "draw engine", "untap/doubler", "blink", "ETB payoff", "cost reducer", "board-count scaler", "token maker"}


@lru_cache(maxsize=1)
def local_metadata():
    root = ROOT / "data"
    cards = {card["name"]: card for card in json.loads((root / "card_catalog.json").read_text(encoding="utf-8"))}
    metadata = json.loads((root / "value_metadata.json").read_text(encoding="utf-8")) if (root / "value_metadata.json").exists() else {}
    return cards, metadata


def value_synergy(names, cards, roles, metadata, postings, tokens=""):
    board = []
    counts = token_counts(tokens)
    scalers = []
    links = []
    for name in names:
        if name not in cards:
            continue
        card = cards[name]
        rank = card.get("edhrec_rank")
        mana = card.get("mana_value")
        tags = roles.get(name, [])
        combos = len(postings.get(name, []))
        types, scale_types, *_ = metadata.get(name, ([], []))
        counts.update(types)
        counts.update(["permanent"] if types else [])
        fields = {
            "rank": 35 * max(0, 1 - log1p(rank) / log1p(32643)) if rank else 0,
            "combos": 25 * min(1, log1p(combos) / log1p(500)),
            "roles": 25 * min(1, len(set(tags) & ENGINE_ROLES) / 3),
            "mana": 15 / (1 + mana / 3) if mana is not None and "land" not in types else 0,
        }
        board.append({"name": name, "value": round(sum(fields.values()), 1), "badges": tags, "breakdown": fields})
        for kind in scale_types:
            scalers.append((name, kind))
    unique = list(dict.fromkeys(row["name"] for row in board))
    for source, target, verb, reason in LINKS:
        for left in unique:
            for right in unique:
                restrict = metadata.get(left, ([], [], {}))
                required_type = restrict[2].get(source) if len(restrict) == 3 else None
                target_types = metadata.get(right, ([], []))[0]
                if source == "untap/doubler" and not required_type:
                    continue
                artifact = required_type == "artifact" and target_types and "Mycosynth Lattice" in names
                if (left != right and source in roles.get(left, ()) and target in roles.get(right, ())
                        and (not required_type or required_type in target_types or artifact)):
                    if left == "Clock of Omens" and source == "untap/doubler":
                        links.append(f"Clock of Omens can untap {right} by tapping two untapped artifacts you control.")
                    else:
                        links.append(f"{left} {verb} {right} {reason}.")
    if "Magda, Brazen Outlaw" in unique:
        if "Roaming Throne" in unique:
            links.append("Roaming Throne doubles Magda’s Treasure trigger if you chose Dwarf.")
        for name in unique:
            if "creature tap outlet" in roles.get(name, ()):
                links.append(f"{name} can tap an untapped Dwarf as part of its crew cost, triggering Magda if you control both.")
    scale_hits = [(name, kind, counts[kind]) for name, kind in dict.fromkeys(scalers) if counts[kind]]
    base = sum(sum(row["breakdown"].values()) for row in board) / max(1, len(board))
    breakdown = dict(base=round(.65 * base, 2), links=round(25 * min(1, len(links) / 3), 2),
                     scalers=round(10 * min(1, sum(n for _, _, n in scale_hits) / 7), 2))
    return {
        "percent": round(sum(breakdown.values()), 1), "breakdown": breakdown, "cards": board,
        "explanation": links + [f"{name} scales with the {n} {kind} card(s) on this board."
                                for name, kind, n in scale_hits],
    }


def print_value(result):
    parts = result["breakdown"]
    print(f"Value/Synergy: {result['percent']:.1f}% (heuristic; card value {parts['base']}, pair links {parts['links']}, board scalers {parts['scalers']} points)")
    for card in result["cards"]:
        print(f"  {card['name']}: {card['value']:.1f}/100 [{', '.join(card['badges']) or 'no role badge'}]")
    for explanation in result["explanation"]:
        print(f"  {explanation}")
