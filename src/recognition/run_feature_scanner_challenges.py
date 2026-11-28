"""Generate fresh boards after a perfect fixed-test run of the calibrated scanner."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / ".cache/feature-scanner-joint"
SEEDS = (601111, 734297, 950473)
BOARD_COMPLETED = re.compile(rb"^(?:dev|test) board \d+/\d+:")


def run_benchmark(command, log_path, timeout=60):
    """Stop the worker when startup or any single board stops making progress."""
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with log_path.open("wb") as output, log_path.open("rb") as progress:
        with subprocess.Popen(command, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
                              creationflags=flags) as process:
            deadline = monotonic() + timeout
            while True:
                try:
                    return process.wait(timeout=min(.5, max(.01, deadline - monotonic())))
                except subprocess.TimeoutExpired:
                    if any(BOARD_COMPLETED.match(line) for line in progress.readlines()):
                        deadline = monotonic() + timeout
                    if monotonic() >= deadline:
                        if os.name == "nt":
                            try:
                                subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                                               capture_output=True, creationflags=flags, timeout=5, check=False)
                            except (OSError, subprocess.TimeoutExpired):
                                pass
                        if process.poll() is None:
                            process.kill()
                        raise subprocess.TimeoutExpired(command, timeout)


def verified(path):
    data = json.loads(path.read_text(encoding="utf8"))
    if not data.get("calibrated") or not data.get("centered") or data.get("split") != "test":
        raise ValueError("Expected a calibrated, centered test benchmark")
    for file, digest in data["code_sha256"].items():
        actual = hashlib.sha256((ROOT / "src/recognition" / file).read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError(f"Frozen benchmark source changed: {file}")
    perfect = (data["visible"] > 0 and data["false_boxes"] == 0
               and all(data[key] == data["visible"] for key in ("detected", "oracle_top1", "pipeline_top1")))
    if data["perfect"] != perfect:
        raise ValueError("Report counters disagree with the perfect score")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=WORK)
    parser.add_argument("--verifier", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    args = parser.parse_args()
    current = verified(args.prior)
    if not current["perfect"]:
        raise SystemExit("The fixed test is not perfect yet.")
    verifier_hash = hashlib.sha256(args.verifier.read_bytes()).hexdigest() if args.verifier else None
    if current.get("verifier_sha256") != verifier_hash:
        raise ValueError("The provided verifier does not match the fixed test")
    if any(abs(seed - current["seed"]) < current["boards"] for seed in args.seeds):
        parser.error("Challenge seeds must not overlap the fixed test")
    ordered_seeds = sorted(args.seeds)
    if any(right - left < current["boards"] for left, right in zip(ordered_seeds, ordered_seeds[1:])):
        parser.error("Challenge seeds must not overlap each other")
    interior_evidence = current.get("interior_evidence", False)
    incomplete = False
    args.output.mkdir(parents=True, exist_ok=True)
    for seed in args.seeds:
        path = args.output / f"challenge-{seed}-{args.version}.json"
        if not path.exists():
            command = [sys.executable, str(ROOT / "src/recognition/feature_scanner_benchmark.py"),
                       "--split", "test", "--calibrated", "--centered", "--seed", str(seed),
                       "--output", str(path)]
            if args.verifier:
                command.extend(("--verifier", str(args.verifier)))
            if interior_evidence:
                command.append("--interior-evidence")
            if current.get("crop_landmarks"):
                command.append("--crop-landmarks")
            try:
                status = run_benchmark(command, path.with_suffix(".log"))
            except subprocess.TimeoutExpired:
                with (ROOT / "docs/BLOCKERS.md").open("a", encoding="utf8") as blockers:
                    blockers.write(f"\n- A board in feature scanner challenge {seed} exceeded 60 seconds. "
                                   "The incomplete challenge was skipped.\n")
                incomplete = True
                continue
            if status:
                print(f"Challenge {seed} exited with {status}; see {path.with_suffix('.log')}", flush=True)
                incomplete = True
                continue
        result = verified(path)
        match_keys = ("code_sha256", "boards", "centered", "calibrated", "interior_evidence", "verifier_sha256",
                      "crop_landmarks")
        if result["seed"] != seed or any(result.get(key) != current.get(key) for key in match_keys):
            raise ValueError("The challenge does not match the frozen benchmark configuration")
        keys = ("seed", "visible", "detected", "false_boxes", "oracle_top1", "pipeline_top1", "perfect")
        print(json.dumps({key: result[key] for key in keys}), flush=True)
        if not result["perfect"]:
            return 1
    return int(incomplete)


if __name__ == "__main__":
    raise SystemExit(main())
