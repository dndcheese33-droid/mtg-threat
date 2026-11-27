"""Export paper token metadata and appearance vectors from Scryfall Unique Artwork."""

from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import re

import cv2

from art_match import ROOT, descriptor
from augment_art import fetch_card


SOURCE = ROOT / "data/unique-artwork.jsonl.gz"
INDEX = ROOT / "data/token_art.jsonl"
WEB = ROOT / "web/data"
PERMANENT_TYPES = {"artifact", "creature", "enchantment", "land", "planeswalker", "battle"}


def token_faces(card):
    if card["layout"] not in {"token", "double_faced_token"} or "paper" not in card["games"]:
        return
    for side, face in enumerate(card.get("card_faces") or [card]):
        front = face.get("type_line", "").partition("\u2014")[0].lower()
        types = sorted(set(re.findall(r"[a-z]+", front)) & PERMANENT_TYPES)
        if not types:
            continue
        print_id = f'{card["id"]}:1' if side else card["id"]
        url = face.get("image_uris", {}).get("small") or face.get("image_uris", {}).get("normal")
        path = card["scryfall_uri"].removeprefix("https://scryfall.com/").partition("?")[0]
        yield [face["name"], print_id, types, path], url


def export(filename, name, rows):
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    asset = f"window.{name} = {payload};\n".encode("utf-8")
    if len(asset) >= 20_000_000:
        raise ValueError(f"{filename} exceeds the project file limit")
    path = WEB / filename
    staging = path.with_suffix(".part")
    staging.write_bytes(asset)
    staging.replace(path)
    print(f"{filename}: {len(rows):,} rows, {len(asset):,} bytes", flush=True)


def main():
    cv2.setNumThreads(1)
    jobs = {}
    faces = []
    with gzip.open(SOURCE, "rt", encoding="utf-8") as source:
        for card in map(json.loads, source):
            for face, url in token_faces(card):
                faces.append(face)
                name, print_id, *_ = face
                if url:
                    jobs[print_id] = (print_id, name, url)
    export("tokens.js", "MTG_TOKEN_FACES", faces)

    rows = {}
    if INDEX.exists():
        with INDEX.open(encoding="utf-8") as source:
            rows = {row[0]: row for line in source if line.endswith("\n") and (row := json.loads(line))}
    pending = {id_: job for id_, job in jobs.items() if id_ not in rows}
    with INDEX.open("a", encoding="utf-8", newline="\n", buffering=1) as output, ThreadPoolExecutor(max_workers=8) as pool:
        for batch in range(0, len(pending), 200):
            for card in pool.map(fetch_card, list(pending.values())[batch:batch+200]):
                if card is None:
                    continue
                print_id, name, photo = card
                row = [print_id, name, descriptor(photo).hex()]
                output.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                rows[print_id] = row
            print(f"{len(jobs.keys() & rows.keys()):,}/{len(jobs):,} token artwork references", flush=True)
    export("token_art.js", "MTG_TOKEN_ART", [[name, art, 0, id_] for id_, name, art in rows.values() if id_ in jobs])
    missing = jobs.keys() - rows.keys()
    if missing:
        raise SystemExit(f"{len(missing):,} token images failed. Run this command again to resume.")


if __name__ == "__main__":
    main()
