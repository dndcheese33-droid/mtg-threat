"""Run bounded, resumable joint scanner trials and freeze the chosen holdout run."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / ".cache/joint-scanner-v1"
PROFILES = ("mixed", "grid", "partial", "textured")


def evaluate(work, profile, seed, count, split, challenge=None, sections=False, rotated=False, threshold=None,
             public_manifest=None, box_quality=False):
    key = f"{split}-{profile}-{seed}-{count}" + (f"-challenge-{challenge}" if challenge is not None else "")
    report = work / f"{key}.json"
    if report.exists():
        return json.loads(report.read_text(encoding="utf8"))
    command = [sys.executable, str(ROOT / "src/recognition/joint_scanner_trial.py"),
               "--profile", profile, "--train-seed", str(seed), "--train-scenes", str(count),
               "--split", split, "--output", str(report), "--evaluation-cache", str(work / "frozen-scenes")]
    if challenge is not None:
        command.extend(("--evaluation-seed", str(challenge)))
    if sections:
        command.append("--sections")
    if rotated:
        command.append("--rotated-proposals")
    if threshold is not None:
        command.extend(("--threshold", str(threshold)))
    if public_manifest is not None:
        command.extend(("--public-manifest", str(public_manifest)))
    if box_quality:
        command.append("--box-quality")
    print(f"Running {key}", flush=True)
    with (work / f"{key}.log").open("wb") as stream:
        try:
            run = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, timeout=60)
        except subprocess.TimeoutExpired:
            with (ROOT / "docs/BLOCKERS.md").open("a", encoding="utf8") as log:
                log.write(f"\n- Joint scanner trial {key} exceeded 60 seconds and was skipped.\n")
            return None
    if run.returncode != 0:
        print(f"{key} failed. See {key}.log.", flush=True)
        return None
    results = json.loads(report.read_text(encoding="utf8"))
    print(json.dumps({"run": key, "baseline": results["baseline"], "trained": results["trained"]}), flush=True)
    return results


def score(report):
    row = report["trained"]
    return row["pipeline_top1"], row["pipeline_top5"], row["detected"], -row["false_boxes"]


def eligible(report):
    baseline, trained = report["baseline"], report["trained"]
    return (trained["pipeline_top1"] >= baseline["pipeline_top1"]
            and trained["pipeline_top5"] >= baseline["pipeline_top5"]
            and trained["detected"] >= max(1, baseline["detected"] * .85)
            and trained["false_boxes"] <= baseline["false_boxes"])


def perfect(report):
    row = report["trained"]
    return row["visible"] > 0 and row["false_boxes"] == 0 and all(
        row[key] == row["visible"] for key in ("detected", "oracle_top1", "pipeline_top1"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=8)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--sections", action="store_true")
    parser.add_argument("--rotated-proposals", action="store_true")
    parser.add_argument("--public-sample", action="store_true", help="Snapshot the currently cached public print list.")
    parser.add_argument("--box-quality", action="store_true", help="Fit continuous box quality.")
    args = parser.parse_args()
    work = args.work
    work.mkdir(parents=True, exist_ok=True)
    summary = work / "summary.json"
    if summary.exists():
        raise SystemExit("The report already exists.")
    public_manifest = None
    if args.public_sample:
        public_manifest = work / "public-training-snapshot.json"
        if not public_manifest.exists():
            source = ROOT / ".cache/hf-mtg-identity-sample/manifest.json"
            public_manifest.write_bytes(source.read_bytes())
    deadline = monotonic() + args.hours * 3600
    runs = []
    for iteration in range(args.rounds):
        for profile in PROFILES:
            if (work / "stop").exists() or monotonic() >= deadline:
                break
            trial = evaluate(work, profile, 97631 + iteration * 1000, 24 + 8 * iteration, "dev",
                             sections=args.sections, rotated=args.rotated_proposals, public_manifest=public_manifest,
                             box_quality=args.box_quality)
            if trial:
                runs.append(trial)
        if (work / "stop").exists() or monotonic() >= deadline:
            break
    winner = max((trial for trial in runs if eligible(trial)), key=score, default=None)
    heldout = None
    if winner and not (work / "stop").exists() and monotonic() < deadline:
        heldout = evaluate(work, winner["profile"], winner["train_seed"], winner["train_scenes"], "test",
                           sections=args.sections, rotated=args.rotated_proposals,
                           threshold=winner.get("detector_threshold"), public_manifest=public_manifest,
                           box_quality=args.box_quality)
    challenges = []
    previous = heldout
    for challenge in (601111, 734297, 950473):
        if not previous or not perfect(previous) or (work / "stop").exists() or monotonic() >= deadline:
            break
        previous = evaluate(work, winner["profile"], winner["train_seed"], winner["train_scenes"], "test",
                            challenge, args.sections, args.rotated_proposals, winner.get("detector_threshold"),
                            public_manifest, args.box_quality)
        if previous:
            challenges.append(previous)
    with summary.open("x", encoding="utf8") as stream:
        json.dump({"development": runs, "selected": winner, "heldout": heldout, "challenges": challenges}, stream, indent=2)
        stream.write("\n")
    print(f"Finished with {len(runs)} development reports. See {summary}", flush=True)


if __name__ == "__main__":
    main()
