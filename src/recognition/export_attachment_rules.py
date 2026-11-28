"""Export Commander-legal Equipment and Aura rules for partial scans."""

import gzip
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]


def export_attachment_rules():
    source = ROOT / "data/scryfall-oracle-cards.jsonl.gz"
    matches = set()
    with gzip.open(source, "rt", encoding="utf-8") as handle:
        for line in handle:
            card = json.loads(line)
            if card.get("legalities", {}).get("commander") != "legal":
                continue
            for face in card.get("card_faces") or (card,):
                subtypes = face.get("type_line", "").partition("—")[2].split()
                for kind in ("Aura", "Equipment"):
                    if kind in subtypes:
                        text = face.get("oracle_text") or ""
                        # Shared reminder text cannot establish an identity.
                        clauses = tuple(re.sub(r"\([^)]*\)", "", text).splitlines())
                        matches.add((card["name"], kind, tuple(line.strip() for line in clauses if line.strip())))
    payload = json.dumps(sorted(matches), ensure_ascii=False, separators=(",", ":"))
    target = ROOT / "web/data/attachment_rules.js"
    target.write_text(f"window.MTG_ATTACHMENT_RULES = {payload};\n", encoding="utf-8", newline="\n")
    print(f"Exported {len(matches)} attachment faces to {target}")


if __name__ == "__main__":
    export_attachment_rules()
