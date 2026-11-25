"""Measure top-1/top-5 recognition and latency at several catalog sizes."""

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path

from build_catalog import build_catalog
from recognize import identify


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
    reference_ids = {entry["scryfall_id"] for entry in hash_entries}
    holdout_ids = {Path(case["image"]).stem for case in cases}
    overlap = reference_ids & holdout_ids
    if overlap:
        raise ValueError(f"Reference and final-test printings overlap: {sorted(overlap)}")

    cards = build_catalog(max(args.sizes))
    combo_names = {card["name"] for card in cards if card.get("combo_piece")}
    ranked_cards = [card for card in cards if card.get("edhrec_rank") is not None and not card.get("combo_piece")]
    ranked_cards.sort(key=lambda card: (card["edhrec_rank"], card["name"].casefold()))

    rows = []
    for size in args.sizes:
        names = combo_names | {card["name"] for card in ranked_cards[:size]}
        if size <= 40 and not combo_names:
            names = {entry["name"] for entry in hash_entries}
        correct_top1 = correct_top5 = failures = 0
        latencies = []
        for case in cases:
            start = time.perf_counter()
            try:
                result = identify(ROOT / case["image"], candidate_names=names)
                candidates = [entry["name"] for entry in result.get("candidates", [])]
                predicted = result["name"]
            except LookupError:
                candidates, predicted = [], ""
                failures += 1
            latencies.append((time.perf_counter() - start) * 1000)
            correct_top1 += predicted == case["name"]
            correct_top5 += case["name"] in candidates[:5]

        total = len(cases)
        rows.append({
            "catalog_size": len(names),
            "top1_accuracy": round(correct_top1 / total, 4) if total else 0,
            "top5_accuracy": round(correct_top5 / total, 4) if total else 0,
            "mean_latency_ms": round(statistics.mean(latencies), 2) if latencies else 0,
            "heldout_count": total,
            "failures": failures,
            "failure_notes": "Fewer than 100 held-out alternate printings" if total < 100 else "",
        })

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
    if len(cases) < 100:
        print(f"Warning: only {len(cases)} held-out alternate printings are available; 100+ evaluation is not satisfied.")


if __name__ == "__main__":
    main()
