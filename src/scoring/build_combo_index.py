"""Count Commander Spellbook variants for the names in the card hash database."""

import json
import gzip
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPELLBOOK = ROOT / "data" / "commander-spellbook-variants.json.gz"
CARD_HASHES = ROOT / "src" / "recognition" / "card_hashes.json"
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
    with CARD_HASHES.open("r", encoding="utf-8") as source:
        wanted = {entry["name"] for entry in json.load(source)}

    counts = {name: 0 for name in sorted(wanted)}
    variants_seen = 0
    for variant in iter_variants(SPELLBOOK):
        variants_seen += 1
        names = {
            use.get("card", {}).get("name")
            for use in variant.get("uses", [])
            if use.get("card", {}).get("name") in wanted
        }
        for name in names:
            counts[name] += 1

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps({"variants_seen": variants_seen, "combo_counts": counts}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Indexed {variants_seen:,} Spellbook variants for {len(wanted)} cards: {OUTPUT}")


if __name__ == "__main__":
    main()
