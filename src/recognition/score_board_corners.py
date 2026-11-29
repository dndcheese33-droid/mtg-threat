"""Re-score detector replays without any identity or artwork matcher input."""

import argparse
import json
from pathlib import Path

from board_corner_metrics import aggregate, score_frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--hybrid", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = json.loads(args.previous.read_text(encoding="utf-8"))["boards"]
    hybrid = json.loads(args.hybrid.read_text(encoding="utf-8"))["boards"]
    reports, by_split = {}, {}
    for key, item in hybrid.items():
        base = raw[key]
        frame = base["frame"]
        proposals = {"current": base["arms"]["baseline"]["boxes"],
                     "learned": base["arms"]["shared"]["boxes"],
                     **{arm: item[arm]["boxes"] for arm in ("plane","hybrid")}}
        report = {name: score_frame(frame, boxes) for name, boxes in proposals.items()}
        reports[key] = report
        split = by_split.setdefault(frame["split"], {})
        for name, score in report.items():
            split.setdefault(name, []).extend(score["labels"])
    summary = {split: {name: aggregate(rows) for name, rows in arms.items()} for split, arms in by_split.items()}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"summary":summary,"boards":reports},indent=2)+"\n",encoding="utf-8")
    for split, arms in summary.items():
        for name, totals in arms.items():
            print(split,name,totals["all"],"occluded",totals["occluded"],flush=True)


if __name__ == "__main__":
    main()
