"""Build pHash references for Commander-legal Equipment and Aura rules boxes."""

import argparse
import gzip
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image

import build_art_index
from art_match import ROOT, descriptor
from build_art_index import HEADERS, RATE_LOCK


ATTACHMENT = re.compile(r"\b(?:Equipment|Aura)\b")
# Standard and extended-art frames have different rules-box heights.
RULES_BOXES = [(16, 129, 144, 194), (16, 141, 144, 195)]


def jobs(manifest):
    with gzip.open(manifest, "rt", encoding="utf-8") as source:
        for line in source:
            card = json.loads(line)
            if card.get("legalities", {}).get("commander") != "legal":
                continue
            for index, face in enumerate([card] if card.get("image_uris") else card.get("card_faces", [])):
                _, _, subtypes = face.get("type_line", "").partition(" — ")
                if not ATTACHMENT.search(subtypes):
                    continue
                if url := face.get("image_uris", {}).get("normal"):
                    yield card["name"], card["id"], index, url


def reference(job):
    name, print_id, face, url = job
    with RATE_LOCK:
        time.sleep(max(0, .105 - (time.monotonic() - build_art_index.last_start)))
        build_art_index.last_start = time.monotonic()
    response = requests.get(url, headers=HEADERS, timeout=(6, 15))
    response.raise_for_status()
    with Image.open(BytesIO(response.content)) as source:
        image = source.convert("RGB").resize((160, 224), Image.Resampling.BILINEAR)
    hashes = []
    for bounds in RULES_BOXES:
        sample = Image.new("RGB", (160, 224))
        sample.paste(image.crop(bounds).resize((128, 84), Image.Resampling.BILINEAR), (16, 32))
        hashes.append(descriptor(sample).hex())
    return [name, print_id, face, hashes]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    output = ROOT / "web/data/partial_rules.js"
    prefix = "window.MTG_PARTIAL_RULES="
    rows = json.loads(output.read_text(encoding="ascii").removeprefix(prefix).strip().removesuffix(";")) if output.exists() else []
    seen = {(name, print_id, face) for name, print_id, face, _ in rows}
    pending = [job for job in jobs(args.manifest) if job[:3] not in seen]

    def fetch(job):
        for attempt in range(3):
            try:
                return reference(job)
            except (requests.RequestException, OSError) as error:
                if attempt == 2:
                    print(f"{job[0]}: {error}", flush=True)
                else:
                    time.sleep(attempt + 1)

    with ThreadPoolExecutor(max_workers=12) as pool:
        for index, row in enumerate(pool.map(fetch, pending), 1):
            if row:
                rows.append(row)
            if index % 200 == 0:
                print(f"Processed {index}/{len(pending)} faces", flush=True)
    if rows:
        output.write_text(prefix + json.dumps(sorted(rows), separators=(",", ":")) + ";\n", encoding="ascii")
    print(f"{len(rows)} rules-box references, {len(seen) + len(pending) - len(rows)} pending.")


if __name__ == "__main__":
    main()
