"""Cache a bounded, labeled public MTG sample for offline identification trials."""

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
    OUTPUT.mkdir(parents=True, exist_ok=True)
    endpoint = "https://datasets-server.huggingface.co/first-rows"
    response = requests.get(endpoint, params={"dataset": DATASET, "config": "default", "split": "train"},
                            timeout=(5, 12))
    response.raise_for_status()
    rows = response.json()["rows"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        pending = [pool.submit(download, row) for row in rows]
        results = []
        for item in pending:
            try:
                result = item.result()
            except (OSError, ValueError, requests.RequestException) as error:
                print(type(error).__name__, flush=True)
                continue
            if result:
                results.append(result)
    (OUTPUT / "manifest.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    print(f"Cached {len(results)} images with labels from {DATASET}.", flush=True)


if __name__ == "__main__":
    main()
