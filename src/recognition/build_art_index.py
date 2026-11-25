"""Build resumable Scryfall unique-artwork descriptors. Images stay in memory."""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import gzip
from io import BytesIO
import json
import time
from threading import Lock, local

import requests
from PIL import Image

from art_match import ROOT, INDEX, descriptor

HEADERS = {"User-Agent": "MTGThreatDemo/0.2 (educational recognition project)", "Accept": "*/*"}
BULK = ROOT / "data/unique-artwork.jsonl.gz"
LOG = ROOT / "docs/PROGRESS.md"
HTTP = local()
RATE_LOCK = Lock()
last_start = 0.0


def download_manifest():
    if BULK.exists():
        return
    response = requests.get("https://api.scryfall.com/bulk-data/unique-artwork", headers=HEADERS, timeout=20)
    response.raise_for_status()
    url = response.json()["jsonl_download_uri"]
    part = BULK.with_suffix(".part")
    with requests.get(url, headers=HEADERS, timeout=60, stream=True) as download:
        download.raise_for_status()
        with part.open("wb") as output:
            for chunk in download.iter_content(1024 * 1024):
                output.write(chunk)
    part.replace(BULK)


def card_images(card):
    if card.get("legalities", {}).get("commander") != "legal" or card["layout"] in {"token", "double_faced_token", "art_series", "emblem"}:
        return
    for i, face in enumerate([card] if card.get("image_uris") else card.get("card_faces", [])):
        if url := face.get("image_uris", {}).get("small"):
            yield (card["id"] if i == 0 else f'{card["id"]}:{i}', card["name"], url)


def entries():
    harvested_names = set()
    with gzip.open(BULK, "rt", encoding="utf-8") as source:
        for line in source:
            for job in card_images(json.loads(line)):
                harvested_names.add(job[1])
                yield job
    # The Oracle snapshot includes a few legal names without their own
    # Unique Artwork row. Use its printing as a fallback for those names.
    oracle = ROOT / "data/scryfall-oracle-cards.jsonl.gz"
    if oracle.exists():
        with gzip.open(oracle, "rt", encoding="utf-8") as source:
            for line in source:
                card = json.loads(line)
                if card["name"] not in harvested_names:
                    yield from card_images(card)


def extract(job):
    global last_start
    id_, name, url = job
    try:
        if not hasattr(HTTP, "session"):
            HTTP.session = requests.Session()
            HTTP.session.headers.update(HEADERS)
        with RATE_LOCK:
            remaining = .105 - (time.monotonic() - last_start)
            if remaining > 0:
                time.sleep(remaining)
            last_start = time.monotonic()
        with HTTP.session.get(url, timeout=(6, 12)) as response:
            response.raise_for_status()
            with Image.open(BytesIO(response.content)) as image:
                return [id_, name, descriptor(image).hex()]
    except (requests.RequestException, OSError, ValueError) as error:
        print(f"Retry on next run: {id_} ({type(error).__name__})", flush=True)
        return None


def progress(message):
    print(message, flush=True)
    with LOG.open("a", encoding="utf-8") as output:
        output.write(f"\n- Artwork index: {message}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--passes", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--prioritize", default="", help="Pipe-separated names to index first")
    args = parser.parse_args()
    download_manifest()
    seen = set()
    covered_names = set()
    if INDEX.exists():
        with INDEX.open("rb+") as source:
            while line := source.readline():
                if not line.endswith(b"\n"):
                    source.seek(-len(line), 1)
                    source.truncate()
                    break
                id_, name, _ = json.loads(line)
                seen.add(id_)
                covered_names.add(name)
    jobs = [job for job in entries() if job[0] not in seen]
    preferred = set(args.prioritize.split("|")) - {""}
    first_by_name = {}
    for job in jobs:
        if job[1] not in covered_names:
            first_by_name.setdefault(job[1], job[0])
    jobs.sort(key=lambda job: (job[1] not in preferred, first_by_name.get(job[1]) != job[0]))
    pending = jobs[:args.limit]
    progress(f"{len(seen):,} cached, {len(jobs):,} pending; scheduled {len(pending):,}.")
    with INDEX.open("a", encoding="utf-8", newline="\n", buffering=1) as output, ThreadPoolExecutor(max_workers=12) as pool:
        inflight = deque()
        initial = len(seen)
        def finish_one():
            if row := inflight.popleft().result():
                output.write(json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n")
                seen.add(row[0])
                if (len(seen) - initial) % 1024 == 0:
                    progress(f"{len(seen):,} descriptors saved.")
        for attempt in range(args.passes):
            retry = [job for job in pending if job[0] not in seen]
            if not retry:
                break
            if attempt:
                progress(f"Retry pass {attempt + 1} for {len(retry):,} images.")
            for job in retry:
                if len(inflight) >= 24:
                    finish_one()
                inflight.append(pool.submit(extract, job))
            while inflight:
                finish_one()
    remaining = sum(job[0] not in seen for job in jobs)
    progress(f"Run ended with {len(seen):,} descriptors saved and {remaining:,} still pending.")
    if args.export and remaining == 0:
        from export_art_index import export, seed
        rows = seed()
        with INDEX.open(encoding="utf-8") as source:
            rows.extend(json.loads(line) for line in source)
        export(rows)
        progress("Full artwork index exported to web/data/art.")


if __name__ == "__main__":
    main()
