"""Export art feature vectors in bounded JS shards, leaving combo assets untouched."""
import argparse
import json
from pathlib import Path

from PIL import Image

from art_match import INDEX, LOCAL, ROOT, descriptor


def seed():
    known = json.loads((LOCAL.parent / "card_hashes.json").read_text(encoding="utf-8"))
    rows = []
    for entry in known:
        path = ROOT / "data/card-images" / (entry["scryfall_id"] + ".jpg")
        if path.exists():
            with Image.open(path) as image:
                rows.append([entry["scryfall_id"], entry["name"], descriptor(image).hex()])
    LOCAL.write_text(json.dumps(rows, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return rows


def export(rows):
    output = ROOT / "web/data/art"
    output.mkdir(exist_ok=True)
    rows = list({r[0]: [r[1], r[2], 0, r[0].split(":")[0]] for r in rows}.values())
    size = 2048
    names = []
    total = 0
    for index, start in enumerate(range(0, len(rows), size)):
        file = f"{index:03d}.js"
        payload = "window.MTG_ART_ROWS.push(..." + json.dumps(rows[start:start + size], ensure_ascii=False, separators=(",", ":")) + ");\n"
        encoded = payload.encode("utf-8")
        assert len(encoded) < 20_000_000
        (output / file).write_bytes(encoded)
        total += len(encoded)
        names.append(file)
    (output / "manifest.js").write_text("window.MTG_ART_SHARDS=" + json.dumps(names) + ";\n", encoding="ascii")
    print(f"{len(rows):,} descriptors, {len(names)} shards, {total:,} shard bytes, {LOCAL.stat().st_size:,} seed bytes")


def export_augmented(rows):
    folder = ROOT / "web/data/augmented"
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for start in range(0, len(rows), 4096):
        name = f"{start // 4096:03d}.js"
        data = [[label, vector, .012 if key.endswith(":clean") else .035 if key.endswith(":extreme") else .022, key.split(":")[0]]
                for key, label, vector in rows[start:start + 4096]]
        payload = "window.MTG_AUG_ROWS.push(..." + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ");\n"
        encoded = payload.encode("utf-8")
        if len(encoded) >= 20_000_000:
            raise ValueError("Expanded artwork shard exceeds the project file limit")
        (folder / name).write_bytes(encoded)
        files.append(name)
    temp = folder / "manifest.part"
    temp.write_text("window.MTG_AUG_SHARDS=" + json.dumps(files) + ";\n", encoding="ascii")
    temp.replace(folder / "manifest.js")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-only", action="store_true")
    args = parser.parse_args()
    rows = seed()
    if INDEX.exists() and not args.seed_only:
        with INDEX.open(encoding="utf-8") as source:
            rows.extend(json.loads(line) for line in source if line.strip() and line.endswith("\n"))
    export(rows)


if __name__ == "__main__":
    main()
