"""Train progressively larger offline corner models as new train shards arrive."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

import pyarrow.parquet as parquet


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / ".cache/hf-mtg-detection"
WORK = ROOT / ".cache/hf-corner-trial-v1"
SIZES = (160, 320, 640)


def available_rows():
    paths = sorted(INPUT.rglob("train-*.parquet"))
    return sum(parquet.ParquetFile(path).metadata.num_rows for path in paths[1:])


def evaluate(size, development):
    marker = "dev" if development else "test"
    offset = 0 if development else 150
    filename = f"growth-{marker}-extra-trees-{size}-offset-{offset}.json"
    report = WORK / filename
    if not report.exists():
        argv = [sys.executable, str(ROOT / "src/recognition/train_public_corner_trial.py"), "--worker",
                "--grow", "--train-limit", str(size), "--model", "extra-trees", "--test-offset", str(offset)]
        if development:
            argv.append("--development")
        with (WORK / f"{filename}.log").open("wb") as stream:
            try:
                result = subprocess.run(argv, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, timeout=60)
            except subprocess.TimeoutExpired:
                with (ROOT / "docs/BLOCKERS.md").open("a", encoding="utf8") as blockers:
                    blockers.write(f"\n- Corner growth trial {marker}/{size} exceeded 60 seconds and was skipped.\n")
                return None
        if result.returncode:
            return None
    return json.loads(report.read_text(encoding="utf8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=8)
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    summary = WORK / "growth-summary.json"
    if summary.exists():
        raise SystemExit("This growth version is already evaluated")
    stop = WORK / "growth-stop"
    deadline = monotonic() + args.hours * 3600
    development = {}
    for size in SIZES:
        print(f"Waiting for {size} training boards outside the reserved development shard.", flush=True)
        while not stop.exists() and monotonic() < deadline:
            if available_rows() >= size:
                break
            sleep(min(30, max(0, deadline - monotonic())))
        if stop.exists() or monotonic() >= deadline:
            break
        data = evaluate(size, True)
        if data:
            development[size] = data
            print(json.dumps({"size": size, "development": data}), flush=True)
    selected = max(development, key=lambda size: (
        development[size]["proposal_budgets"]["16"]["visible_corners_reached"],
        development[size]["proposal_average_precision"]), default=None)
    holdout = None
    if selected and not stop.exists() and monotonic() < deadline:
        holdout = evaluate(selected, False)
    summary.write_text(json.dumps({"development": development, "selected": selected, "heldout": holdout},
                                  indent=2) + "\n", encoding="utf8")
    print(f"Finished. Results: {summary}", flush=True)


if __name__ == "__main__":
    main()
