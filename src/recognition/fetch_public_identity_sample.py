"""Cache a bounded, labeled public MTG sample for offline identification trials."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from PIL import Image
import requests


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / ".cache/hf-mtg-identity-sample"
DATASET = "acidtib/tcg-mtg-cards"
MAX_BYTES = 2_000_000


def download(record):
    row = record["row"]
    label = json.loads(row["text"])
    printing = str(UUID(label["id"]))
    path = OUTPUT / f"{printing}.jpg"
    address = row["image"]["src"]
    host = urlsplit(address).hostname or ""
    if host != "huggingface.co" and not host.endswith(".huggingface.co"):
        return None
    if not path.exists():
        with requests.get(address, timeout=(5, 10), stream=True) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    return None
        temporary = path.with_suffix(".part")
        temporary.write_bytes(data)
        with Image.open(temporary) as image:
            image.verify()
        temporary.replace(path)
    return {"id": printing, "name": label["name"], "source": DATASET}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=1, help="Number of 100-row pages to cache locally.")
    parser.add_argument("--page-stride", type=int, default=3000, help="Spacing between row offsets.")
    args = parser.parse_args()
    if not 1 <= args.pages <= 32 or args.page_stride < 100:
        parser.error("Use 1–32 pages with a stride of at least 100.")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    endpoint = "https://datasets-server.huggingface.co/rows"
    manifest = OUTPUT / "manifest.json"
    existing = json.loads(manifest.read_text(encoding="utf8")) if manifest.exists() else []
    results = {row["id"]: row for row in existing}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for page in range(args.pages):
            try:
                response = requests.get(endpoint, params={"dataset": DATASET, "config": "default",
                                        "split": "train", "offset": args.page_stride * page, "length": 100},
                                        timeout=(5, 12))
                response.raise_for_status()
                rows = response.json()["rows"]
            except (ValueError, requests.RequestException) as error:
                print(f"Skipped image page {page + 1}: {type(error).__name__}", flush=True)
                continue
            pending = [pool.submit(download, row) for row in rows]
            for item in pending:
                try:
                    result = item.result()
                except (OSError, ValueError, requests.RequestException) as error:
                    print(type(error).__name__, flush=True)
                    continue
                if result:
                    results[result["id"]] = result
            temporary = manifest.with_suffix(".part")
            temporary.write_text(json.dumps(list(results.values()), indent=2) + "\n", encoding="utf8")
            temporary.replace(manifest)
            print(f"Public sample page {page + 1}/{args.pages}: {len(results)} cached images.", flush=True)
    print(f"Cached {len(results)} images with labels from {DATASET}.", flush=True)


if __name__ == "__main__":
    main()
