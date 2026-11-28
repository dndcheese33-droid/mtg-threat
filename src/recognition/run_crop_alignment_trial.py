"""Tune a Standard crop fallback on development data, then run a frozen comparison."""

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / ".cache/crop-alignment-trial-v1"
BLOCKERS = ROOT / "docs/BLOCKERS.md"
CONFIGS = {
    "small": {"step": .05, "minScore": .73, "margin": .026},
    "medium": {"step": .075, "minScore": .73, "margin": .026},
    "strict": {"step": .075, "minScore": .77, "margin": .040},
}


def run(split, label, config=None):
    log = WORK / f"{split}-{label}.log"
    output = WORK / f"{split}-{label}.json"
    args = [sys.executable, str(ROOT / "tests/check_imperfect_crops.py"), "--split", split,
            "--output", str(output)]
    if config:
        script = WORK / f"{label}.js"
        script.write_text("window.cropAlignmentTrial = " + json.dumps(config) + ";\n" +
                          (ROOT / "tests/crop_alignment_trial.js").read_text(encoding="utf8"), encoding="utf8")
        args.extend(("--baseline", str(script)))
    print(f"Running {split} / {label}", flush=True)
    with log.open("wb") as stream:
        process = subprocess.Popen(args, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
        try:
            code = process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, timeout=8, check=False)
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            with BLOCKERS.open("a", encoding="utf8") as blockers:
                blockers.write(f"\n- Crop alignment trial {split} / {label} reached 60 seconds and was skipped.\n")
            return None
    if code or not output.exists():
        print(f"{label} failed with code {code}. See {log.name}.", flush=True)
        return None
    results = json.loads(output.read_text(encoding="utf8"))["metrics"]
    metrics = results["before" if config else "current"]
    print(json.dumps(metrics, sort_keys=True), flush=True)
    return metrics


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    summary = WORK / "summary.json"
    if summary.exists():
        raise SystemExit("This version has already completed. Reuse its output.")
    baseline = run("dev", "standard")
    trials = {name: run("dev", name, config) for name, config in CONFIGS.items()}
    finalists = []
    for name, trial in trials.items():
        if not trial or not baseline:
            continue
        if (trial["clean"]["top1"] >= baseline["clean"]["top1"]
                and trial["clean"]["top5"] >= baseline["clean"]["top5"]
                and trial["perturbed"]["top5"] >= baseline["perturbed"]["top5"]
                and trial["perturbed"]["top1"] > baseline["perturbed"]["top1"]):
            finalists.append(name)
    winner = max(finalists, key=lambda name: (trials[name]["perturbed"]["top1"],
                 -trials[name]["perturbed"]["median_ms"])) if finalists else None
    final = {}
    if winner:
        # Both arms in one run. The fixture harness writes the unmodified
        # Standard arm alongside the candidate's metrics.
        result = run("final", winner, CONFIGS[winner])
        if result:
            path = WORK / f"final-{winner}.json"
            final = json.loads(path.read_text(encoding="utf8"))["metrics"]
    report = {"development_baseline": baseline, "development_candidates": trials, "selected": winner, "final": final}
    summary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(f"Finished. Summary: {summary}", flush=True)


if __name__ == "__main__":
    main()
