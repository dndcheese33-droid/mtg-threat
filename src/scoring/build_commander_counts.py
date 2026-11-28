"""Build offline card inclusion statistics for commander suggestions."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[2]
SAMPLE = Path(__file__).with_name("commander_edhrec_sample.json")
DEFAULT_INPUT = ROOT / ".cache/commander-precons.parquet"
OUTPUT = ROOT / "web/data/commander_counts.js"


def read_map(filename):
    text = (ROOT / "web/data" / filename).read_text(encoding="utf-8")
    return json.loads(text.split("=", 1)[1].strip().removesuffix(";"))


def build_precon_counts(path, commanders, cards):
    totals = Counter()
    inclusion = defaultdict(Counter)
    for batch in pq.ParquetFile(path).iter_batches(columns=["type", "commanders", "cards"]):
        for deck in batch.to_pylist():
            leaders = deck["commanders"]
            if deck["type"] != "Commander Deck" or len(leaders) != 1 or leaders[0] not in commanders:
                continue
            name = leaders[0]
            totals[name] += 1
            inclusion[name].update({row["name"] for row in deck["cards"]
                                    if row["section"] == "main" and row["name"] in cards})
    return {"sampleSize": totals.total(),
            "profiles": {name: {"total": total, "cards": dict(sorted(inclusion[name].items()))}
                         for name, total in sorted(totals.items())}}


def read_edhrec_counts(path, commanders, cards):
    data = json.loads(path.read_text(encoding="utf-8"))
    for name, profile in data["profiles"].items():
        if name not in commanders or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", profile["slug"]):
            raise ValueError(f"Unknown commander or invalid EDHREC slug: {name}")
        limit = profile["total"]
        if type(limit) is not int or limit < 1:
            raise ValueError(f"Expected a positive EDHREC deck total for {name}")
        for card, count in profile["cards"].items():
            if card not in cards or type(count) is not int or not 0 < count <= limit:
                raise ValueError(f"Invalid EDHREC inclusion for {name}: {card}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("precons", type=Path, default=DEFAULT_INPUT, nargs="?")
    parser.add_argument("--edhrec-counts", type=Path, default=SAMPLE, help="Local commander aggregate snapshot.")
    args = parser.parse_args()
    commanders = read_map("commanders.js")
    cards = {card["name"] for card in read_map("card_catalog.js")}
    precons = build_precon_counts(args.precons, commanders, cards)
    precons["sha256"] = sha256(args.precons.read_bytes()).hexdigest()
    edhrec = read_edhrec_counts(args.edhrec_counts, commanders, cards)
    data = {"edhrec": edhrec, "precons": precons}
    body = "window.MTG_COMMANDER_COUNTS = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    if len(body.encode("utf-8")) >= 20_000_000:
        raise ValueError("Commander counts exceed the per-file budget")
    OUTPUT.write_bytes(body.encode("utf-8"))
    print(f"{precons['sampleSize']} official decklists, {len(precons['profiles'])} precon commanders, "
          f"{len(edhrec['profiles'])} EDHREC profiles")


if __name__ == "__main__":
    main()
