"""Audit completed corner-training shards as they arrive in the local cache."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep

from corner_annotations import corners


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / ".cache/hf-mtg-detection"
WORK = ROOT / ".cache/hf-corner-audit"


def inspect_shard(path):
    import pyarrow.parquet as pq

    parquet = pq.ParquetFile(path)
    columns = set(parquet.schema_arrow.names)
    if not {"image", "annotation"} <= columns:
        raise ValueError(f"Required columns missing from {path.name}: {sorted(columns)}")
    visible = hidden = rows_checked = 0
    groups = {0, parquet.num_row_groups // 2, parquet.num_row_groups - 1}
    for group in sorted(index for index in groups if index >= 0):
        batches = parquet.iter_batches(batch_size=4, columns=["image", "annotation"], row_groups=[group])
        for row in next(batches).to_pylist():
            photo = row["image"]
            if isinstance(photo, dict):
                photo = photo.get("bytes")
            if not isinstance(photo, bytes) or not photo:
                raise ValueError(f"Image bytes missing in {path.name}")
            for _, _, is_visible in corners(row["annotation"]):
                if is_visible:
                    visible += 1
                else:
                    hidden += 1
            rows_checked += 1
    return {"file": path.name, "bytes": path.stat().st_size, "rows": parquet.metadata.num_rows,
            "sampled_rows": rows_checked, "visible_corners": visible, "hidden_corners": hidden}


def audit(path):
    try:
        completed = subprocess.run([sys.executable, __file__, "--inspect", str(path)],
                                   check=True, capture_output=True, text=True, encoding="utf-8", timeout=60)
        return {**json.loads(completed.stdout), "status": "ok"}
    except subprocess.TimeoutExpired:
        with (ROOT / "docs/BLOCKERS.md").open("a", encoding="utf-8") as log:
            log.write(f"\n- Corner dataset audit timed out after 60 seconds for {path.name}. Skipped.\n")
        return {"file": path.name, "status": "timeout"}
    except subprocess.CalledProcessError as error:
        return {"file": path.name, "status": "failed", "error": error.stderr[-1200:].strip()}


def monitor(folder, hours):
    WORK.mkdir(parents=True, exist_ok=True)
    report = WORK / "shards.jsonl"
    stop_file = WORK / "stop"
    seen = {}
    if report.exists():
        for line in report.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            seen[record["file"]] = record["status"]
    end = monotonic() + hours * 3600
    print(f"Auditing completed shards for up to {hours:g} hours. Stop file: {stop_file}", flush=True)
    while not stop_file.exists() and monotonic() < end:
        for path in sorted(folder.rglob("*.parquet")):
            if stop_file.exists() or monotonic() >= end:
                break
            if path.name in seen:
                continue
            item = audit(path)
            with report.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(item) + "\n")
            seen[path.name] = item["status"]
            print(json.dumps(item), flush=True)
        if len(seen) >= 59:
            break
        remaining = end - monotonic()
        if remaining > 0 and not stop_file.exists():
            sleep(min(remaining, 30))
    print(f"Audit ended with {sum(status == 'ok' for status in seen.values())} valid shards.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=INPUT)
    parser.add_argument("--hours", type=float, default=8)
    parser.add_argument("--inspect", type=Path)
    args = parser.parse_args()
    if args.inspect:
        print(json.dumps(inspect_shard(args.inspect)))
    else:
        monitor(args.input, args.hours)


if __name__ == "__main__":
    main()
