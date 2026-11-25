"""Report unique-artwork coverage and verify the current browser feature export."""

import argparse
import json
from pathlib import Path

from art_match import INDEX, LOCAL, ROOT
from build_art_index import BULK, entries


def summary():
    expected = {id_: name for id_, name, _ in entries()}
    rows = {}
    with INDEX.open(encoding="utf-8") as source:
        for line in source:
            if line.endswith("\n"):
                id_, name, vector = json.loads(line)
                if len(bytes.fromhex(vector)) != 52:
                    raise ValueError(f"Incorrect feature length for {id_}")
                rows[id_] = name
    complete = set(expected).issubset(rows)
    expected_names = set(expected.values())
    present_names = set(rows.values()) & expected_names
    folder = ROOT / "web/data/art"
    manifest = (folder / "manifest.js").read_text(encoding="utf-8").strip()
    shards = [folder / file for file in json.loads(manifest.removeprefix("window.MTG_ART_SHARDS=").removesuffix(";"))]
    counts = []
    for shard in shards:
        if shard.stat().st_size >= 20_000_000:
            raise ValueError(f"Browser shard exceeds the file budget: {shard.name}")
        text = shard.read_text(encoding="utf-8").strip()
        counts.append(len(json.loads(text.removeprefix("window.MTG_ART_ROWS.push(...").removesuffix(");"))))
    seed = {row[0] for row in json.loads(LOCAL.read_text(encoding="utf-8"))}
    browser_rows = sum(counts)
    return dict(
        expected=len(expected), local=len(rows), missing=len(set(expected) - set(rows)),
        legal_names=len(expected_names), names_indexed=len(present_names),
        browser_rows=browser_rows, web_shards=len(shards),
        web_bytes=sum(path.stat().st_size for path in shards) + (folder / "manifest.js").stat().st_size,
        largest_shard=max(path.stat().st_size for path in shards),
        bulk_bytes=BULK.stat().st_size, local_bytes=INDEX.stat().st_size,
        complete=complete and browser_rows == len(set(rows) | seed),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-full", action="store_true")
    args = parser.parse_args()
    state = summary()
    print(json.dumps(state))
    if args.require_full and not state["complete"]:
        raise SystemExit(1)
