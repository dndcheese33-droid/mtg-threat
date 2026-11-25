"""Export compact static combo and card lookup JSON for the web app."""

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "recognition"))
from build_catalog import build_catalog  # noqa: E402
from roles import tag_oracle_text  # noqa: E402

COMBO_INDEX = ROOT / "data" / "combo_index.json"
WEB_DATA = ROOT / "web" / "data"
MAX_FILE_BYTES = 19_000_000
POPULAR_COMBO_LIMIT = 1000
POPULAR_CARD_RANK_LIMIT = 150
MAX_UNIQUE_PIECES_FOR_FULL_COVERAGE = 2


def write_bounded(path, payload):
    encoded = (json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    if len(encoded) >= MAX_FILE_BYTES:
        raise ValueError(f"Export would exceed the 19 MB web asset limit: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded)
    return len(encoded)


def write_script_data(path, global_name, payload):
    """Write precomputed JSON as a script so the app also works from file://."""
    encoded = (
        f"window.{global_name} = "
        + json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        + ";\n"
    ).encode("utf-8")
    if len(encoded) >= MAX_FILE_BYTES:
        raise ValueError(f"Export would exceed the 19 MB web asset limit: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded)
    return len(encoded)


def main():
    with COMBO_INDEX.open("r", encoding="utf-8") as source:
        full = json.load(source)
    combo_counts = full.get("combo_counts", {})
    combos = full.get("combos", {})
    ranked_combo_ids = sorted(
        combos,
        key=lambda combo_id: (
            -sum(combo_counts.get(name, 0) for name in combos[combo_id].get("cards", {})),
            combo_id,
        ),
    )
    catalog = build_catalog(1000)
    popular_card_names = {
        card["name"]
        for card in catalog
        if isinstance(card.get("edhrec_rank"), int)
        and card["edhrec_rank"] <= POPULAR_CARD_RANK_LIMIT
    }
    selected_ids = set(ranked_combo_ids[:POPULAR_COMBO_LIMIT])
    selected_ids.update(
        combo_id
        for combo_id, combo in combos.items()
        if sum(combo.get("cards", {}).values()) <= MAX_UNIQUE_PIECES_FOR_FULL_COVERAGE
    )
    for name in popular_card_names:
        selected_ids.update(full.get("by_card", {}).get(name, []))
    ids = sorted(selected_ids, key=lambda combo_id: combo_id)
    chosen = {combo_id: combos[combo_id] for combo_id in ids}
    by_card = {
        name: [combo_id for combo_id in combo_ids if combo_id in chosen]
        for name, combo_ids in full.get("by_card", {}).items()
    }
    by_card = {name: combo_ids for name, combo_ids in by_card.items() if combo_ids}
    role_index = {card["name"]: tag_oracle_text(card.get("oracle_text", "")) for card in catalog}
    board_bytes = write_bounded(
        WEB_DATA / "board_index.json",
        {"by_card": by_card, "combos": chosen, "roles": role_index},
    )
    board_script_bytes = write_script_data(
        WEB_DATA / "board_index.js", "MTG_BOARD_INDEX",
        {"by_card": by_card, "combos": chosen, "roles": role_index},
    )
    public_catalog = [
        {
            key: card[key]
            for key in ("name", "edhrec_rank", "combo_piece", "mana_value", "color_identity")
        }
        for card in catalog
    ]
    catalog_bytes = write_bounded(WEB_DATA / "card_catalog.json", public_catalog)
    catalog_script_bytes = write_script_data(WEB_DATA / "card_catalog.js", "MTG_CARD_CATALOG", public_catalog)
    print(
        f"Exported {len(chosen):,} combos (top {POPULAR_COMBO_LIMIT} by combo frequency, all combos "
        f"with at most {MAX_UNIQUE_PIECES_FOR_FULL_COVERAGE} total pieces, and all combos for "
        f"{len(popular_card_names)} catalog cards ranked in the top {POPULAR_CARD_RANK_LIMIT}; "
        f"{board_bytes:,} bytes JSON / {board_script_bytes:,} bytes JS) "
        f"and card catalog ({catalog_bytes:,} bytes JSON / {catalog_script_bytes:,} bytes JS)."
    )


if __name__ == "__main__":
    main()
