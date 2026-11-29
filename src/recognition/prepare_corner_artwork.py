"""Inventory Commander artwork and index locally imported full card images."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from board_quad_scenes import Print, SPLIT_SEEDS, card_kind, order_key


def records(path):
    with path.open("rb") as probe:
        compressed = probe.read(2) == b"\x1f\x8b"
    opener = gzip.open if compressed else open
    with opener(path, "rt", encoding="utf-8-sig") as src:
        first = src.read(1)
        while first and first.isspace():
            first = src.read(1)
        if first != "[":
            yield from (json.loads(line) for line in [first+src.readline()] if line.strip())
            yield from (json.loads(line) for line in src if line.strip())
            return
        decoder = json.JSONDecoder()
        buffer = ""
        while True:
            buffer = buffer.lstrip(" \n\t\r,")
            if buffer.startswith("]"):
                return
            try:
                value, end = decoder.raw_decode(buffer)
            except json.JSONDecodeError:
                chunk = src.read(65536)
                if not chunk:
                    raise ValueError(f"Truncated JSON array at {path}") from None
                buffer += chunk
            else:
                yield value
                buffer = buffer[end:]


def inventory(metadata, folders):
    images = {}
    for directory in folders:
        if not directory.is_dir():
            raise ValueError(f"Missing artwork folder {directory}")
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                images.setdefault(path.stem.lower(), path)
    catalog, cached, checked = {}, {}, set()
    for path in metadata:
        for row in records(path):
            identifier = row["id"]
            if identifier in checked:
                continue
            checked.add(identifier)
            if row.get("legalities", {}).get("commander") != "legal" or "paper" not in row.get("games", []):
                continue
            face = (row.get("card_faces") or [{}])[0]
            artwork = row.get("illustration_id") or face.get("illustration_id")
            if not artwork:
                continue
            border = "black" if row.get("border_color") == "black" else "other"
            catalog.setdefault(artwork, set()).add(border)
            if image := images.get(identifier.lower()):
                key = artwork, border
                document = {"id": identifier, "name": row["name"], "artwork": artwork, "border": border,
                            "kind": card_kind(row.get("type_line", "")), "file": str(image),
                            "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}
                if key not in cached or identifier < cached[key]["id"]:
                    cached[key] = document
    # Exact reused image bytes stay in the same split even if catalog IDs disagree.
    parent = {row["artwork"]: row["artwork"] for row in cached.values()}

    def root(artwork):
        while parent[artwork] != artwork:
            artwork = parent[artwork]
        return artwork

    seen = {}
    for row in sorted(cached.values(), key=lambda value: value["id"]):
        previous = seen.setdefault(row["sha256"], row["artwork"])
        parent[root(row["artwork"])] = root(previous)
    parts = {name: [] for name in SPLIT_SEEDS}
    for row in sorted(cached.values(), key=lambda value: order_key(value["id"])):
        bucket = int.from_bytes(order_key(root(row["artwork"]))[:4], "big") % 100
        split = "test" if bucket < 15 else "dev" if bucket < 30 else "train"
        parts[split].append(row)
    return {"metadata": [str(path) for path in metadata], "catalogue_illustrations": len(catalog),
            "catalogue_with_black_border": sum("black" in border for border in catalog.values()),
            "cached_counts": {name: dict(Counter(row["border"] for row in rows)) for name, rows in parts.items()},
            "splits": parts}


def training_manifest(path, policy):
    """Keep a common mixed development and test split for both training policies."""
    manifest = json.loads(path.read_text(encoding="utf-8"))["splits"]
    parts = {}
    for split, rows in manifest.items():
        found = []
        for row in rows:
            if policy == "black" and split == "train" and row["border"] != "black":
                continue
            file = Path(row["file"])
            if hashlib.sha256(file.read_bytes()).hexdigest() != row["sha256"]:
                raise ValueError(f"Imported artwork changed: {file.name}")
            found.append(Print(row["id"], row["name"], row["artwork"], row["kind"], file, row["border"]))
        if not found:
            raise ValueError(f"No imported assets for {split}")
        parts[split] = found
    return parts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, action="append", required=True)
    parser.add_argument("--images", type=Path, action="append", required=True, help="Folder of print-ID named images")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = inventory([path.resolve() for path in args.metadata], [path.resolve() for path in args.images])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print({key:value for key,value in report.items() if key != "splits"}, flush=True)


if __name__ == "__main__":
    main()
