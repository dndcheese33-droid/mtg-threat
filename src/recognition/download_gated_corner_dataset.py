"""Resume authorized MTG corner shards in bounded HTTP byte ranges."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic, sleep

import requests
from huggingface_hub import HfApi, hf_hub_url
from huggingface_hub.utils import build_hf_headers


ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / ".cache/hf-mtg-detection"
STOP = FOLDER / "stop-download"
REPO = "gabraken/mtg-detection"
RANGE_BYTES = 16 * 1024 * 1024
RESPONSE_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")


def paths(name):
    target = (FOLDER / name).resolve()
    if not target.is_relative_to(FOLDER.resolve()) or target.suffix != ".parquet":
        raise ValueError("Expected a parquet path inside the dataset folder")
    return target, target.with_suffix(".parquet.part")


def receive(name, revision, size):
    target, partial = paths(name)
    target.parent.mkdir(parents=True, exist_ok=True)
    url = hf_hub_url(REPO, name, repo_type="dataset", revision=revision)
    auth = build_hf_headers(token=True)
    with requests.Session() as session:
        while not STOP.exists():
            start = partial.stat().st_size if partial.exists() else 0
            if start == size:
                partial.replace(target)
                print(f"Ready: {name}", flush=True)
                return 0
            if start > size:
                raise ValueError("Partial shard is larger than the expected size")
            end = min(size - 1, start + RANGE_BYTES - 1)
            headers = {**auth, "Accept-Encoding": "identity", "Range": f"bytes={start}-{end}"}
            with session.get(url, headers=headers, stream=True, timeout=(8, 18)) as response:
                response.raise_for_status()
                match = RESPONSE_RANGE.fullmatch(response.headers.get("Content-Range", ""))
                if response.status_code != 206 or not match or tuple(map(int, match.groups())) != (start, end, size):
                    raise OSError("Server did not return the requested bytes")
                with partial.open("ab") as stream:
                    for chunk in response.iter_content(512 * 1024):
                        stream.write(chunk)
                if partial.stat().st_size != end + 1:
                    raise OSError("Incomplete range")
    return 2


def supervise(entry, revision, deadline):
    target, partial = paths(entry.rfilename)
    if target.exists() and target.stat().st_size == entry.size:
        return True
    command = [sys.executable, __file__, "--worker", entry.rfilename, revision, str(entry.size)]
    for attempt in range(3):
        if STOP.exists() or monotonic() >= deadline:
            return False
        with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as worker:
            last_size = -1
            last_progress = monotonic()
            while worker.poll() is None:
                length = partial.stat().st_size if partial.exists() else 0
                now = monotonic()
                if length > last_size:
                    last_size = length
                    last_progress = now
                if STOP.exists() or now >= deadline or now - last_progress > 75:
                    worker.kill()
                    break
                sleep(4)
            if worker.wait(timeout=8) == 0 and target.exists() and target.stat().st_size == entry.size:
                print(f"Ready: {entry.rfilename}", flush=True)
                return True
        print(f"Interrupted attempt {attempt + 1}: {entry.rfilename} at {last_size} bytes", flush=True)
    if not STOP.exists() and monotonic() < deadline:
        with (ROOT / "docs/BLOCKERS.md").open("a", encoding="utf8") as log:
            log.write(f"\n- Skipped gated shard {entry.rfilename} after three interrupted download attempts.\n")
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=8)
    parser.add_argument("--worker", nargs=3, metavar=("FILE", "REVISION", "SIZE"))
    args = parser.parse_args()
    if args.worker:
        name, revision, size = args.worker
        try:
            raise SystemExit(receive(name, revision, int(size)))
        except (OSError, ValueError, requests.RequestException) as error:
            print(type(error).__name__, file=sys.stderr)
            raise SystemExit(1)
    deadline = monotonic() + args.hours * 3600
    info = HfApi().dataset_info(REPO, files_metadata=True)
    files = [entry for entry in info.siblings if entry.rfilename.endswith(".parquet")]
    # Prioritize training shards so growth studies can begin during transfer.
    files.sort(key=lambda entry: ("/train-" not in entry.rfilename, entry.rfilename))
    print(f"Resuming {len(files)} shards. Stop file: {STOP}", flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        done = list(pool.map(lambda entry: supervise(entry, info.sha, deadline), files))
    print(f"Verified {sum(done)}/{len(files)} complete shards.", flush=True)


if __name__ == "__main__":
    main()
