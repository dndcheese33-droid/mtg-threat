"""Build Equipment and Aura hashes for full bottoms and tight rules crops."""

import argparse
import gzip
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import requests
from PIL import Image

import build_art_index
from art_match import ROOT, descriptor
from build_art_index import HEADERS, RATE_LOCK


ATTACHMENT = re.compile(r"\b(?:Equipment|Aura)\b")
# Keep the type-line cutoff and tight boxes aligned with web/art.js.
ATTACHMENT_CROP_TOP = .56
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


def region_hash(image, bounds, *, bilinear=False):
    crop = image.crop(bounds)
    if bilinear:
        thumbnail = Image.fromarray(cv2.resize(np.asarray(crop), (128, 84), interpolation=cv2.INTER_LINEAR))
    else:
        thumbnail = crop.resize((128, 84), Image.Resampling.BILINEAR)
    sample = Image.new("RGB", (160, 224))
    sample.paste(thumbnail, (16, 32))
    return descriptor(sample, bilinear=bilinear).hex()


def reference(job, rules_hashes, image_dir):
    name, print_id, face, url = job
    image_path = image_dir / f"{print_id}-{face}.jpg" if image_dir else None
    if image_path and image_path.is_file():
        image_file = image_path
    else:
        with RATE_LOCK:
            time.sleep(max(0, .105 - (time.monotonic() - build_art_index.last_start)))
            build_art_index.last_start = time.monotonic()
        response = requests.get(url, headers=HEADERS, timeout=(6, 15))
        response.raise_for_status()
        image_file = BytesIO(response.content)
    with Image.open(image_file) as source:
        image = source.convert("RGB")
    if rules_hashes is None:
        canonical = image.resize((160, 224), Image.Resampling.BILINEAR)
        rules_hashes = [region_hash(canonical, bounds) for bounds in RULES_BOXES]
    top = round(image.height * ATTACHMENT_CROP_TOP)
    bottom_hash = region_hash(image, (0, top, image.width, image.height), bilinear=True)
    return [name, print_id, face, rules_hashes, bottom_hash]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--image-dir", type=Path, help="Optional cached normal images named PRINT_ID-FACE.jpg.")
    args = parser.parse_args()
    output = ROOT / "web/data/partial_rules.js"
    prefix = "window.MTG_PARTIAL_RULES="
    rows = json.loads(output.read_text(encoding="ascii").removeprefix(prefix).strip().removesuffix(";")) if output.exists() else []
    references = {tuple(row[:3]): row for row in rows}
    pending = [job for job in jobs(args.manifest) if len(references.get(job[:3], ())) < 5]

    def fetch(job):
        prior = references.get(job[:3])
        for attempt in range(3):
            try:
                return reference(job, prior[3] if prior else None, args.image_dir)
            except (requests.RequestException, OSError) as error:
                if attempt == 2:
                    print(f"{job[0]}: {error}", flush=True)
                else:
                    time.sleep(attempt + 1)

    completed = 0
    with ThreadPoolExecutor(max_workers=12) as pool:
        for index, row in enumerate(pool.map(fetch, pending), 1):
            if row:
                references[tuple(row[:3])] = row
                completed += 1
            if index % 200 == 0:
                print(f"Processed {index}/{len(pending)} faces", flush=True)
    if completed:
        rows = sorted(references.values())
        output.write_text(prefix + json.dumps(rows, separators=(",", ":")) + ";\n", encoding="ascii")
    full_bottoms = sum(len(row) == 5 for row in references.values())
    print(f"{full_bottoms} full-bottom references, {len(pending) - completed} pending.")


if __name__ == "__main__":
    main()
