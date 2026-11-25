"""Measure top-1/top-5 recognition and latency at several catalog sizes."""

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path

from PIL import Image

from build_catalog import build_catalog
from build_card_db import image_hashes
from recognize import _card_views, identify


ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "data" / "test-labels.json"
HASH_DB = ROOT / "src" / "recognition" / "card_hashes.json"
OUTPUT = ROOT / "results" / "accuracy_vs_catalog.csv"
CHART = ROOT / "results" / "accuracy_vs_catalog.svg"
SIZES = (40, 100, 250, 500, 1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=SIZES)
    args = parser.parse_args()
    cases = json.loads(LABELS.read_text(encoding="utf-8"))
    hash_entries = json.loads(HASH_DB.read_text(encoding="utf-8"))
    # Reserve distinct local printings from the reference image pool. The held-out
    # IDs are removed from the recognition hash index for every evaluation.
    image_ids = {path.stem for path in (ROOT / "data" / "card-images").glob("*.jpg")}
    grouped = {}
    for entry in sorted(hash_entries, key=lambda row: row["scryfall_id"]):
        if entry["scryfall_id"] in image_ids:
            grouped.setdefault(entry["name"], []).append(entry)
    alternate_holdout = [entry for name in sorted(grouped) for entry in grouped[name][:3]]
    if len(alternate_holdout) < 101:
        raise ValueError(f"Need 101+ local held-out alternate printings; found {len(alternate_holdout)}")
    holdout_ids = {entry["scryfall_id"] for entry in alternate_holdout}
    heldout_cases = [
        {"image": ROOT / "data" / "card-images" / f"{entry['scryfall_id']}.jpg", "name": entry["name"]}
        for entry in alternate_holdout
    ]
    reference_entries = [entry for entry in hash_entries if entry["scryfall_id"] not in holdout_ids]
    query_hashes = {}
    for case in heldout_cases:
        with Image.open(case["image"]) as image:
            query_hashes[case["image"]] = [image_hashes(view) for view in _card_views(image)]

    cards = build_catalog(max(args.sizes))
    combo_names = {card["name"] for card in cards if card.get("combo_piece")}
    ranked_cards = [card for card in cards if card.get("edhrec_rank") is not None and not card.get("combo_piece")]
    ranked_cards.sort(key=lambda card: (card["edhrec_rank"], card["name"].casefold()))

    rows = []
    for size in args.sizes:
        names = combo_names | {card["name"] for card in ranked_cards[:size]}
        if size <= 40:
            names |= {entry["name"] for entry in hash_entries}
        correct_top1 = correct_top5 = failures = 0
        latencies = []
        for case in heldout_cases:
            start = time.perf_counter()
            try:
                result = identify(
                    case["image"], candidate_names=names, database_entries=reference_entries,
                    query_hashes=query_hashes[case["image"]],
                )
                candidates = [entry["name"] for entry in result.get("candidates", [])]
                predicted = result["name"]
            except LookupError:
                candidates, predicted = [], ""
                failures += 1
            latencies.append((time.perf_counter() - start) * 1000)
            correct_top1 += predicted == case["name"]
            correct_top5 += case["name"] in candidates[:5]

        total = len(heldout_cases)
        rows.append({
            "catalog_size": len(names),
            "top1_accuracy": round(correct_top1 / total, 4) if total else 0,
            "top5_accuracy": round(correct_top5 / total, 4) if total else 0,
            "mean_latency_ms": round(statistics.mean(latencies), 2) if latencies else 0,
            "heldout_count": total,
            "failures": failures,
            "failure_notes": f"Locally reserved alternate printings; {len({case['name'] for case in heldout_cases})} label names; train printings excluded from references",
        })
        print(f"Finished catalog size {len(names)}: top-1={correct_top1}/{total}, top-5={correct_top5}/{total}", flush=True)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]) if rows else [])
        if rows:
            writer.writeheader()
            writer.writerows(rows)
    if rows:
        width, height = 760, 440
        left, right, top, bottom = 80, 24, 28, 70
        plot_width, plot_height = width - left - right, height - top - bottom
        x_for = lambda index: left + (plot_width * index / max(1, len(rows) - 1))
        y_for = lambda value: top + plot_height * (1 - value)
        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
            '<rect width="100%" height="100%" fill="#fff"/>',
            '<text x="380" y="20" text-anchor="middle" font-family="sans-serif" font-size="16">Recognition accuracy vs. catalog size</text>',
        ]
        for tick in range(0, 11, 2):
            value = tick / 10
            y = y_for(value)
            svg.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" stroke="#ddd"/>')
            svg.append(f'<text x="{left-12}" y="{y+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11">{value:.1f}</text>')
        for metric, color in (("top1_accuracy", "#1565c0"), ("top5_accuracy", "#d84315")):
            points = " ".join(f'{x_for(i):.1f},{y_for(row[metric]):.1f}' for i, row in enumerate(rows))
            svg.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3"/>')
            for i, row in enumerate(rows):
                x, y = x_for(i), y_for(row[metric])
                svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>')
        for i, row in enumerate(rows):
            svg.append(f'<text x="{x_for(i):.1f}" y="{height-42}" text-anchor="middle" font-family="sans-serif" font-size="10">{row["catalog_size"]}</text>')
        svg.extend([
            f'<text x="{width/2}" y="{height-15}" text-anchor="middle" font-family="sans-serif" font-size="12">Commander-legal catalog cards</text>',
            f'<text x="18" y="{height/2}" transform="rotate(-90 18 {height/2})" text-anchor="middle" font-family="sans-serif" font-size="12">Accuracy</text>',
            '<text x="600" y="36" font-family="sans-serif" font-size="11" fill="#1565c0">Top-1</text>',
            '<text x="660" y="36" font-family="sans-serif" font-size="11" fill="#d84315">Top-5</text>',
            '</svg>',
        ])
        CHART.write_text("\n".join(svg) + "\n", encoding="utf-8")
    for row in rows:
        print(row)
    print(f"Alternate-printing holdout: {len(heldout_cases)} images / {len({case['name'] for case in heldout_cases})} names; {len(reference_entries)} reference hashes remain.")


if __name__ == "__main__":
    main()
