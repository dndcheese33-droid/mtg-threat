"""Export every indexed combo as lazy static shards and the full legal catalog."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "recognition"))
from build_catalog import OUTPUT as CATALOG_PATH
from export_combo_templates import combo_template_data
from export_oracle_rules import export_oracle_rules
from roles import tag_oracle_text

WEB_DATA = ROOT / "web" / "data"
SHARD_COUNT = 256
MAX_BYTES = 20_000_000


def write_script(path, statement, payload):
    data = (statement + json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + ";\n").encode("utf-8")
    if len(data) >= MAX_BYTES:
        raise ValueError(f"{path} exceeds the asset limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data)


def export_catalog(catalog):
    fields = ("name", "edhrec_rank", "combo_piece", "mana_value", "color_identity")
    return write_script(WEB_DATA / "card_catalog.js", "window.MTG_CARD_CATALOG = ",
                        [{key: card[key] for key in fields} for card in catalog])


def main():
    full = json.loads((ROOT / "data" / "combo_index.json").read_text(encoding="utf-8"))
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    combos = full["combos"]
    names = sorted({c["name"] for c in catalog} | set(full["by_card"]))
    name_ids = {name: i for i, name in enumerate(names)}
    by_card = {}
    compact_ids = {}
    buckets = [[] for _ in range(SHARD_COUNT)]
    # Spellbook IDs can have multiple numeric components. Keep them for display
    # while the posting lists use dense integers that encode the shard number.
    for spellbook_id, combo in sorted(combos.items()):
        bucket = hashlib.sha256(spellbook_id.encode()).digest()[0]
        offset = len(buckets[bucket])
        compact_id = offset * SHARD_COUNT + bucket
        compact_ids[spellbook_id] = compact_id
        pieces = [[name_ids[name], qty] for name, qty in combo["cards"].items()]
        for name_id, _ in pieces:
            by_card.setdefault(name_id, []).append(compact_id)
        buckets[bucket].append([
            spellbook_id, pieces, combo["steps"], combo["results"],
            combo["prerequisites"], combo["notable_prerequisites"],
            combo["mana_needed"], combo["identity"],
        ])
    roles = {name_ids[card["name"]]: tags for card in catalog
             if (tags := tag_oracle_text(card["oracle_text"]))}
    sizes = [write_script(WEB_DATA / "combos" / f"{bucket:02x}.js",
                          f"window.MTG_COMBO_SHARDS[{bucket}] = ", rows)
             for bucket, rows in enumerate(buckets)]
    manifest = write_script(WEB_DATA / "board_index.js", "window.MTG_BOARD_INDEX = ",
                            {"names": names, "by_card": by_card, "roles": roles, "shard_count": SHARD_COUNT})
    templates_size = write_script(WEB_DATA / "combo_templates.js", "window.MTG_COMBO_TEMPLATES = ",
                                  combo_template_data(compact_ids, name_ids))
    catalog_size = export_catalog(catalog)
    export_oracle_rules(catalog)
    for obsolete in ("board_index.json", "card_catalog.json"):
        (WEB_DATA / obsolete).unlink(missing_ok=True)
    print(f"{len(combos):,} combos in {SHARD_COUNT} shards; {sum(sizes):,} shard bytes, "
          f"largest {max(sizes):,}; {manifest:,} manifest bytes; {templates_size:,} template bytes; "
          f"{len(catalog):,} legal cards in {catalog_size:,} bytes.")


if __name__ == "__main__":
    main()
