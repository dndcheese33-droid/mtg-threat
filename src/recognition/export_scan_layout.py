"""Build the five scanner reference sets from local Scryfall metadata."""

from base64 import b64encode
import gzip
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "web/data/card_catalog.js"
ORACLE = ROOT / "data/scryfall-oracle-cards.jsonl.gz"
ARTWORK = ROOT / "data/unique-artwork.jsonl.gz"
TOKENS = ROOT / "web/data/tokens.js"
OUTPUT = ROOT / "web/data/scan_types.js"
ART_INDEXES = (ROOT / "data/art_index.jsonl", ROOT / "data/augmented_art.jsonl")
LOWER, UPPER, MIDDLE, ATTACHED, GRAVEYARD, MANUAL = (1, 2, 4, 8, 16, 32)
MANUAL_TYPES = {"Battle", "Planeswalker"}


def face_types(line):
    header, _, subtypes = line.partition("\u2014")
    types = set(header.split())
    subtypes = set(subtypes.split())
    if types & MANUAL_TYPES:
        return MANUAL
    flags = GRAVEYARD
    aura = "Enchantment" in types and "Aura" in subtypes
    equipment = "Artifact" in types and "Equipment" in subtypes
    if "Land" in types:
        flags |= LOWER
    if "Creature" in types:
        flags |= UPPER
    if types & {"Artifact", "Enchantment"} and not types & {"Creature", "Land"} and not aura:
        flags |= MIDDLE
    if aura or equipment:
        flags |= ATTACHED
    return flags


def read_asset(path):
    return json.loads(path.read_text(encoding="utf-8").split("=", 1)[1].strip().removesuffix(";"))


def main():
    catalog = read_asset(CATALOG)
    names = {card["name"] for card in catalog}
    classifications = {}
    face_flags = {}
    rules_flags = {}
    with gzip.open(ORACLE, "rt", encoding="utf-8") as stream:
        for raw in stream:
            card = json.loads(raw)
            if card["name"] not in names or card.get("legalities", {}).get("commander") != "legal":
                continue
            name = card["name"]
            type_lines = ([face.get("type_line", "") for face in card.get("card_faces", [])]
                          or card.get("type_line", "").split(" // "))
            flags = [face_types(line) for line in type_lines]
            if MANUAL in flags:
                classifications[name] = MANUAL
                continue
            mask = 0
            for flag in flags:
                mask |= flag
            classifications[name] = mask
            if len(set(flags)) > 1:
                face_flags[name] = flags
                rules_flags[name] = dict(zip(type_lines, flags, strict=True))
    ordered = bytes(classifications.get(card["name"], 0) for card in catalog)
    token_ids = {card_id for _, card_id, *_ in read_asset(TOKENS)}
    attachments = set()
    with gzip.open(ARTWORK, "rt", encoding="utf-8") as stream:
        for raw in stream:
            card = json.loads(raw)
            if card.get("layout") not in {"token", "double_faced_token"}:
                continue
            for side, face in enumerate(card.get("card_faces") or [card]):
                card_id = f'{card["id"]}:1' if side else card["id"]
                if card_id in token_ids and face_types(face.get("type_line", "")) & ATTACHED:
                    attachments.add(card_id)
    # Browser shards use the front printing ID for links to both faces. Resolve
    # differing face types by descriptor without copying or rebuilding shards.
    face_vectors = {}
    for path in ART_INDEXES:
        with path.open(encoding="utf-8") as stream:
            for raw in stream:
                key, name, vector = json.loads(raw)[:3]
                flags = face_flags.get(name)
                if flags is None:
                    continue
                print_id, *suffixes = key.split(":")
                face = int(suffixes[0]) if suffixes and suffixes[0].isdigit() else 0
                flag = flags[face] if face < len(flags) else 0
                vectors = face_vectors.setdefault(print_id, {})
                fingerprint = vector[:24]
                vectors[fingerprint] = vectors.get(fingerprint, flag) & flag
    # Match the order in card_catalog.js so this asset doesn't repeat every card name.
    asset = {"cards": b64encode(ordered).decode("ascii"), "attachedTokens": sorted(attachments),
             "faceVectors": face_vectors, "mixedFaces": face_flags, "mixedRuleTypes": rules_flags}
    OUTPUT.write_text(f"window.MTG_SCAN_TYPES = {json.dumps(asset, separators=(',', ':'))};\n",
                      encoding="ascii", newline="\n")
    print(f"Classified {len(classifications):,}/{len(catalog):,} catalog names and {len(attachments)} attached token faces "
          f"in {OUTPUT.stat().st_size:,} bytes.")


if __name__ == "__main__":
    main()
