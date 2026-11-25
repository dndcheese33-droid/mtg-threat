"""Build a Commander-legal Spellbook index with combo details and card lookup."""

import json
import gzip
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPELLBOOK = ROOT / "data" / "commander-spellbook-variants.json.gz"
OUTPUT = ROOT / "data" / "combo_index.json"
CHUNK_SIZE = 1024 * 1024


def iter_variants(path):
    """Stream objects from the variants array without loading the 750 MB file."""
    decoder = json.JSONDecoder()
    with path.open("rb") as probe:
        is_gzip = probe.read(2) == b"\x1f\x8b"
    opener = gzip.open if is_gzip else open
    with opener(path, "rt", encoding="utf-8") as source:
        buffer = ""
        while '"variants"' not in buffer:
            chunk = source.read(CHUNK_SIZE)
            if not chunk:
                raise ValueError("Spellbook document has no variants array")
            buffer += chunk
        marker = buffer.index('"variants"')
        start = buffer.index("[", marker) + 1
        buffer = buffer[start:]

        while True:
            buffer = buffer.lstrip()
            if buffer.startswith(","):
                buffer = buffer[1:]
                continue
            if buffer.startswith("]"):
                return
            try:
                variant, end = decoder.raw_decode(buffer)
            except json.JSONDecodeError:
                chunk = source.read(CHUNK_SIZE)
                if not chunk:
                    raise ValueError("Unexpected end of Spellbook variants array")
                buffer += chunk
                continue
            yield variant
            buffer = buffer[end:]


def main():
    combos = {}
    by_card = {}
    counts = {}
    variants_seen = 0
    for variant in iter_variants(SPELLBOOK):
        variants_seen += 1
        if variant.get("legalities", {}).get("commander") is not True:
            continue

        combo_id = str(variant.get("id", ""))
        if not combo_id:
            continue
        quantities = {}
        for use in variant.get("uses", []):
            name = use.get("card", {}).get("name")
            if name:
                quantities[name] = quantities.get(name, 0) + int(use.get("quantity", 1))
        if not quantities:
            continue

        steps = [line.strip() for line in variant.get("description", "").splitlines() if line.strip()]
        results = [
            {
                "name": result.get("feature", {}).get("name", ""),
                "quantity": result.get("quantity", 1),
            }
            for result in variant.get("produces", [])
            if result.get("feature", {}).get("name")
        ]
        combos[combo_id] = {
            "id": combo_id,
            "cards": quantities,
            "steps": steps,
            "results": results,
            "prerequisites": variant.get("easyPrerequisites", ""),
            "notable_prerequisites": variant.get("notablePrerequisites", ""),
            "mana_needed": variant.get("manaNeeded", ""),
            "identity": variant.get("identity", ""),
        }
        for name in quantities:
            by_card.setdefault(name, []).append(combo_id)
            counts[name] = counts.get(name, 0) + 1

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(
            {
                "variants_seen": variants_seen,
                "commander_legal_combos": len(combos),
                "combo_counts": counts,
                "by_card": by_card,
                "combos": combos,
            },
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"Indexed {len(combos):,} Commander-legal combos from {variants_seen:,} variants "
        f"across {len(by_card):,} cards: {OUTPUT}"
    )


if __name__ == "__main__":
    main()
