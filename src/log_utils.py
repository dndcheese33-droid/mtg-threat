"""Utilities for recording model experiment metrics."""

import csv
from datetime import datetime, timezone
from pathlib import Path


RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
EXPERIMENTS_FILE = RESULTS_DIR / "experiments.csv"
FIELDNAMES = ("timestamp", "model_name", "accuracy", "precision", "recall", "notes")


def log_experiment(model_name, accuracy, precision, recall, notes=""):
    """Append one experiment result and return the CSV path.

    Metrics are accepted as supplied so this logger works with different
    evaluation setups. The timestamp is recorded in UTC.
    """
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    write_header = not EXPERIMENTS_FILE.exists() or EXPERIMENTS_FILE.stat().st_size == 0
    with EXPERIMENTS_FILE.open("a", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDNAMES)
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "model_name": model_name,
                "accuracy": accuracy,
                "precision": precision,
                "recall": recall,
                "notes": notes,
            }
        )
    return EXPERIMENTS_FILE
