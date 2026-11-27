"""Export Commander Spellbook's globally popular legal variants by color identity."""
from collections import defaultdict
from heapq import nlargest
import json

from build_combo_index import ROOT, SPELLBOOK, iter_variants


def main():
    buckets = defaultdict(list)
    for row in iter_variants(SPELLBOOK):
        if row.get("legalities", {}).get("commander") is not True or not row.get("popularity"):
            continue
        identity = row.get("identity", "")
        key = "".join(color for color in "WUBRG" if color in identity)
        names = [item["card"]["name"] for item in row.get("uses", [])]
        buckets[key].append((row["popularity"], str(row["id"]), names))
    top = {key: nlargest(25, values, key=lambda row: row[0]) for key, values in buckets.items()}
    out = ROOT / "web/data/popular_combos.js"
    out.write_text("window.MTG_POPULAR_COMBOS=" + json.dumps(top, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(len(top), out.stat().st_size)


if __name__ == "__main__":
    main()
