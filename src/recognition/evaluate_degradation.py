"""Measure recognition over five controlled printing degradations."""

import csv
from io import BytesIO
import json
import time

from PIL import Image, ImageDraw, ImageFilter
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from evaluate_catalog_sizes import ROOT, holdout
from recognize import identify_image


def downscale(image):
    image.thumbnail((75, 105), Image.Resampling.LANCZOS)
    return image


def glare(image):
    reflection = Image.new("L", image.size)
    draw = ImageDraw.Draw(reflection)
    width, height = image.size
    draw.ellipse((0, 0, int(width * .95), int(height * .22)), fill=220)
    mask = reflection.filter(ImageFilter.GaussianBlur(width * .06))
    return Image.composite(Image.new("RGB", image.size, "white"), image, mask)


def jpeg(image):
    encoded = BytesIO()
    image.save(encoded, format="JPEG", quality=12)
    encoded.seek(0)
    with Image.open(encoded) as reopened:
        return reopened.convert("RGB")


def main():
    cases, references = holdout()
    names = [card["name"] for card in json.loads((ROOT / "data/card_catalog.json").read_text(encoding="utf8"))]
    output = ROOT / "results"
    rows = []
    for name, transform in (
        ("Downscale (75×105)", downscale),
        ("Gaussian blur (σ=3px)", lambda image: image.filter(ImageFilter.GaussianBlur(3))),
        ("Rotation (12°)", lambda image: image.rotate(12, Image.Resampling.BICUBIC, expand=True)),
        ("Glare over title", glare),
        ("JPEG (quality 12)", jpeg),
    ):
        top1 = top5 = misses = 0
        start = time.perf_counter()
        for case in cases:
            with Image.open(case["image"]) as source:
                image = transform(source.convert("RGB"))
            try:
                result = identify_image(image, candidate_names=names, database_entries=references)
            except LookupError:
                misses += 1
                continue
            ranked = [candidate["name"] for candidate in result["candidates"]]
            assert ranked[0] == result["name"] and len(set(ranked)) == len(ranked) <= 5
            top1 += ranked[0] == case["name"]
            top5 += case["name"] in ranked
        rows.append(dict(degradation=name, top1=top1, top5=top5, count=len(cases), no_match=misses,
                         elapsed_seconds=round(time.perf_counter() - start, 1)))
        print(rows[-1], flush=True)
    with (output / "recognition_degradation.csv").open("w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    with (output / "accuracy_vs_catalog.csv").open(newline="", encoding="utf8") as file:
        catalog = list(csv.DictReader(file))
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    for key, label, marker, style in (("top1_accuracy", "Top 1", "o", "-"), ("top5_accuracy", "Top 5", "x", "--")):
        ax.plot([int(r["catalog_size"]) for r in catalog], [100 * float(r[key]) for r in catalog],
                marker=marker, linestyle=style, label=label)
    ax.set(xlabel="Commander-legal names", ylabel="Accuracy (%)", ylim=(0, 100),
           title="Recognition by catalog size (111 printings, 37 names)")
    ax.legend()
    fig.savefig(output / "accuracy_vs_catalog.png", dpi=150)
    plt.close(fig)
    clean = catalog[-1]
    labels = ["Clean", *[r["degradation"] for r in rows]]
    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    points = list(range(len(labels)))
    for key, offset, label in (("top1", -.2, "Top 1"), ("top5", .2, "Top 5")):
        ax.bar([point + offset for point in points],
               [float(clean[key + "_accuracy"]) * 100, *[r[key] * 100 / r["count"] for r in rows]],
               width=.4, label=label)
    ax.set(ylabel="Accuracy (%)", ylim=(0, 100), title="Recognition under degradation (111 printings, 37 names)")
    ax.set_xticks(points, labels, rotation=20, ha="right")
    ax.legend()
    fig.savefig(output / "recognition_degradation.png", dpi=150)


if __name__ == "__main__":
    main()
