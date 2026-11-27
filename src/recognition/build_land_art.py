"""Build a full-bleed artwork reference for the basic-land frame."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json

import cv2

from art_match import ROOT, descriptor
from augment_art import fetch_card

BASIC = {"Mountain", "Island", "Plains", "Forest", "Swamp", "Wastes"}
LANDS = ROOT / "data/basic_land_art.jsonl"
OUTPUT = ROOT / "web/data/basic_land_art.js"


def fetch_land(job):
    id_, name, small, normal = job
    return fetch_card((id_, name, small)) or (fetch_card((id_, name, normal)) if normal else None)


def export(rows):
    payload = "window.MTG_BASIC_LAND_ART = " + json.dumps(
        [[name, art, 0, print_id] for print_id, name, art in rows], separators=(",", ":")
    ) + ";\n"
    encoded = payload.encode("utf-8")
    if len(encoded) >= 20_000_000:
        raise ValueError("Basic-land artwork exceeds the web asset limit")
    OUTPUT.write_bytes(encoded)


def main():
    cv2.setNumThreads(1)
    rows = {}
    if LANDS.exists():
        with LANDS.open(encoding="utf-8") as old:
            rows = {row[0]: row for line in old if line.endswith("\n") and (row := json.loads(line))}
    jobs = []
    with gzip.open(ROOT / "data/unique-artwork.jsonl.gz", "rt", encoding="utf-8") as source:
        for line in source:
            card = json.loads(line)
            if (card["name"] in BASIC and card.get("full_art")
                    and card.get("legalities", {}).get("commander") == "legal"
                    and card["id"] not in rows and card.get("image_uris", {}).get("small")):
                jobs.append((card["id"], card["name"], card["image_uris"]["small"],
                             card["image_uris"].get("normal")))
    jobs.sort(key=lambda job: job[1] != "Mountain")
    with LANDS.open("a", encoding="utf-8", buffering=1) as output, ThreadPoolExecutor(max_workers=8) as pool:
        for card in pool.map(fetch_land, jobs):
            if card is None:
                continue
            id_, name, image = card
            row = [id_, name, descriptor(image, full_bleed=True).hex()]
            rows[id_] = row
            output.write(json.dumps(row, separators=(",", ":")) + "\n")
    export(list(rows.values()))
    added = sum(job[0] in rows for job in jobs)
    print(f"{len(rows)} basic-land references. Added {added} of {len(jobs)} pending.")


if __name__ == "__main__":
    main()
