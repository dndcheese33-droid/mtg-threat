"""Build the local board-by-board gallery and review-budget chart from a replay."""

import argparse
from html import escape
import json
from pathlib import Path
import re

import cv2
from PIL import Image, ImageDraw, ImageFont, ImageOps

from board_quad_metrics import eligible, polygon
from board_quad_recovery import polygon_iou


ARM_NAMES = {"baseline": "Current browser", "plane": "Plane-guided recovery",
             "shared": "Learned · shared camera", "independent": "Learned · independent warps"}
ARM_COLORS = {"baseline": "#576570", "plane": "#a05b22", "shared": "#087b68", "independent": "#6950a1"}
PALETTE = {"matched": "#56eed6", "correct": "#b4f472", "guess": "#6fe0ff", "extra": "#ff9b61",
           "duplicate": "#ff86cb", "missed": "#ffd184", "unknown": "#fff5d7"}


def slug(value):
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-")


def annotate(path, items):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    original = image.size
    image.thumbnail((1050, 790), Image.Resampling.LANCZOS)
    width, height = image.size
    scale = (width / original[0], height / original[1])
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=14)
    labels = []
    taken = []
    for identifier, shapes, color in items:
        for shape in shapes:
            points = [(float(x) * scale[0], float(y) * scale[1]) for x, y in shape]
            if len(points) < 3:
                continue
            draw.line([*points, points[0]], fill="#14211c", width=5, joint="curve")
            draw.line([*points, points[0]], fill=color, width=2, joint="curve")
        if not shapes or not len(shapes[0]):
            continue
        x, y = min(shapes[0], key=lambda point: (point[1], point[0]))
        x, y = x * scale[0], y * scale[1]
        badge_w = int(draw.textlength(identifier, font=font)) + 8
        x = min(width - badge_w - 1, max(1, int(x)))
        y = min(height - 19, max(1, int(y) - 19))
        for shift in (0, 20, -20, 40, -40, 60):
            top = min(height - 19, max(1, y + shift))
            if not any(abs(top - other[1]) < 18 and abs(x - other[0]) < badge_w + 4 for other in taken):
                y = top
                break
        taken.append((x, y))
        labels.append((identifier, x, y, badge_w, color))
    for identifier, x, y, badge_w, color in labels:
        draw.rounded_rectangle((x, y, x+badge_w, y+18), radius=3, fill="#1c2625", outline=color, width=1)
        draw.text((x+4, y+1), identifier, fill=color, font=font)
    return image


def truth_items(frame):
    result = []
    for label in frame.get("identity_labels", frame["labels"]):
        if not eligible(label):
            continue
        shapes = [entry["outer"] for entry in label.get("visible_polygons", [])]
        if label["visibility"] >= .65 or not shapes:
            shapes = [label["quad"]]
        result.append((label["id"], shapes, PALETTE["matched"]))
    return result


def mark_reader_crops(frame, arm):
    reading = arm.get("recognition", {})
    regions = reading.get("regions", [])
    matches = {row["region"]: row for row in arm.get("identity", {}).get("matches", [])}
    items, rows = [], []
    for i, region in enumerate(regions):
        card = reading["cards"][region["owner"]]
        display = card["name"] or card["guess"] or "Unresolved"
        match = matches.get(i)
        expected = match["expected"] if match else None
        color = "correct" if expected and card["name"] == expected else "guess" if expected and card["guess"] == expected else "unknown"
        identifier = f"R{i+1}"
        shape = polygon(region, frame["size"])
        items.append((identifier, [shape], PALETTE[color]))
        parent = max((polygon_iou(shape, polygon(box, frame["size"])), f"B{j+1}")
                     for j, box in enumerate(arm["boxes"])) if arm["boxes"] else (0., "")
        rows.append([identifier, parent[1] if parent[0] >= .20 else "–", expected or "–", display,
                     "Confirmed" if card["name"] else "Suggestion" if card["guess"] else "Unresolved", str(card["quantity"])])
    return items, rows


def mark_proposals(frame, arm):
    geometry = arm["geometry"]
    matches = {row["box"]: row["label"] for row in geometry["physical_matches"]}
    extras, dupes = set(geometry["extra_indices"]), set(geometry["duplicate_indices"])
    items, rows = [], []
    for i, proposal in enumerate(arm["boxes"]):
        identifier = f"B{i+1}"
        color = "duplicate" if i in dupes else "extra" if i in extras and frame["exhaustive"] else "matched"
        items.append((identifier, [polygon(proposal, frame["size"])], PALETTE[color]))
        status = "Duplicate" if i in dupes else "Extra" if i in extras and frame["exhaustive"] else "Matched" if i in matches else "Unscored"
        rows.append([identifier, matches.get(i, "–"), status, proposal.get("partial") or "Whole",
                     f"{proposal['score']:.2f}" if "score" in proposal else "–"])
    return items, rows


def table(headings, rows):
    def row(elements, tag):
        return "<tr>" + "".join(f"<{tag}>{escape(str(cell))}</{tag}>" for cell in elements) + "</tr>"
    return ("<table><thead>" + row(headings, "th") + "</thead><tbody>" +
            "".join(row(cells, "td") for cells in rows) + "</tbody></table>")


def gallery(report, output):
    sections, links = [], {}
    for identifier, entry in report["boards"].items():
        if entry["frame"]["split"] == "dev":
            continue
        frame = entry["frame"]
        filename = Path(frame["file"])
        directory = output / slug(identifier)
        directory.mkdir(parents=True, exist_ok=True)
        title = f"{identifier} · {frame['profile']}"
        truth = annotate(filename, truth_items(frame))
        truth.save(directory / "labels.jpg", quality=91)
        relative = directory.relative_to(output).as_posix()
        truth_rows = [[label["id"], label.get("name") or "–", f"{label['visibility']:.0%}",
                       ", ".join(label["tags"]) or "–"]
                      for label in frame.get("identity_labels", frame["labels"])]
        intro = (f"""<section id="{relative}"><h2>{escape(title)}</h2>
        <div class="grid"><article><h3>Reference labels</h3>
        <a href="{relative}/labels.jpg"><img src="{relative}/labels.jpg" loading="lazy" alt="Reference outlines"></a>
        <details><summary>Card names and visibility</summary>{table(("Label", "Name", "Visible", "Board condition"), truth_rows)}</details>
        </article>""")
        arms = []
        for arm, result in entry["arms"].items():
            detector_items, detections = mark_proposals(frame, result)
            reader_items, readers = mark_reader_crops(frame, result)
            annotate(filename, detector_items).save(directory / f"{arm}-boxes.jpg", quality=91)
            annotate(filename, reader_items).save(directory / f"{arm}-reader.jpg", quality=91)
            geom = result["geometry"]
            names = result.get("identity", {})
            scores = (f"{geom['full_matched']}/{geom['full']} full outlines · "
                      f"{geom['visible_matched']}/{geom['visible']} exposed regions · {geom['extras']} extra"
                      if frame["exhaustive"] else "Labeled identity subset")
            scores += (f" · {names['confirmed_correct']} confirmed and {names['displayed_correct']} correct shown names"
                       if names.get("labels") else "")
            arms.append(f"""<article><h3>{ARM_NAMES[arm]}</h3><p>{scores}</p>
                 <a href="{relative}/{arm}-boxes.jpg"><img src="{relative}/{arm}-boxes.jpg" loading="lazy"
                 alt="Detector boxes from {ARM_NAMES[arm]}"></a>
                 <details {'open' if arm in ('baseline', 'shared') else ''}>
                 <summary>Reader crops and names</summary>
                 <a href="{relative}/{arm}-reader.jpg"><img src="{relative}/{arm}-reader.jpg" loading="lazy"
                 alt="Crops passed through the card reader"></a>
                 {table(('Crop', 'Proposal', 'Expected name', 'Reader output', 'Status', 'Row count'), readers)}
                 </details>
                 <details><summary>Detector proposals</summary>
                 {table(('Box', 'Reference label', 'Result', 'Crop', 'Confidence'), detections)}</details></article>""")
        sections.append(intro + "".join(arms) + "</div></section>")
        links.setdefault(frame["split"], []).append(f'<a href="#{relative}">{escape(title)}</a>')
    clarifications = []
    for pair in report["clarification"]:
        rows = [[ARM_NAMES[arm], card["expected"], card["displayed"] or "Unresolved",
                 "Yes" if card["was_fully_hidden"] else "No",
                 f"{card['mapping_iou']:.2f}" if card["mapping_iou"] is not None else "–"]
                for arm, result in pair["arms"].items() for card in result.get("cards", [])]
        overview, closeup = slug(pair["overview"]), slug(pair["closeup"])
        clarifications.append(f"""<article><h3>
             <a href="#{overview}">Overview</a> and <a href="#{closeup}">reveal</a> · {escape(pair['session'])}
             </h3><p>Guide registration {'succeeded' if pair['registration'] else 'did not align'}.</p>
             {table(('Detector', 'Expected', 'Close-up reader', 'Hidden before', 'Mapped quad IoU'), rows)}</article>""")
    nav = "".join(f"<p><strong>{escape(split.title())}</strong> " + " ".join(items) + "</p>" for split, items in links.items())
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>iTyrant board comparison</title>
    <style>
    * {{box-sizing:border-box}} body {{background:#f4f5f0;color:#192923;font:15px/1.48 system-ui;margin:0}}
    main {{max-width:1500px;margin:auto;padding:clamp(16px,4vw,56px)}} h1,h2,h3 {{line-height:1.15}}
    h1 {{font-size:clamp(28px,5vw,52px);margin:0 0 10px}} h2 {{margin:36px 0 14px}}
    a {{color:#07685a}} img {{display:block;width:100%;height:auto;border-radius:6px;background:#16211e}}
    nav a {{display:inline-block;margin:.2rem .25rem .2rem 0;padding:.24rem .45rem;background:#e6ede6;border-radius:4px}}
    .grid {{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,375px),1fr));gap:12px;align-items:start}}
    article {{background:#fff;border:1px solid #d5ddd6;border-radius:8px;padding:12px;min-width:0;overflow:auto}}
    article h3 {{margin:4px 0 8px}} article p {{margin:4px 0 10px}} details {{margin:8px 0}}
    summary {{color:#075949;cursor:pointer;font-weight:650;margin-bottom:7px}}
    table {{border-collapse:collapse;width:100%;font-size:13px}} th,td {{padding:4px 7px;text-align:left;border-bottom:1px solid #e3e7e1}}
    th {{font-weight:670;background:#eff3ef}} .chart {{max-width:1120px}}
    </style></head><body><main><h1>iTyrant board comparison</h1>
    <p>Desktop Edge replay. Orange boxes are extras and pink boxes repeat a matched card. Reader crops
    use green for correct confirmations and blue for correct suggestions. Choose a photo to enlarge it.</p>
    <nav>{nav}</nav><h2>Recall and review load</h2>
    <a href="recall-and-extras.png"><img class="chart" src="recall-and-extras.png" alt="Recall versus extra boxes per board"></a>
    <h2>One close-up per session</h2><div class="grid">{''.join(clarifications)}</div>
    {''.join(sections)}</main></body></html>"""
    path = output / "index.html"
    path.write_text(html, encoding="utf-8")
    return path


def chart(report, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(11.4, 7), sharey="row", layout="constrained")
    for column, split in enumerate(("test", "regression")):
        for row, (hits, denom, title) in enumerate((("full_matched", "full", "Full-card recall"),
                                                    ("visible_matched", "visible", "Exposed-region recall"))):
            axis = axes[row, column]
            axis.set_title(f"{'Frozen synthetic' if split == 'test' else 'Archived regression'} · {title}")
            for arm, entries in report["curves"][split].items():
                direction = sorted(entries, key=lambda point: point["extra_per_board"])
                if not direction[0][denom]:
                    continue
                x = [item["extra_per_board"] for item in direction]
                y = [100 * item[hits] / item[denom] for item in direction]
                axis.plot(x, y, "o-", lw=1.4, ms=3.3, color=ARM_COLORS[arm], label=ARM_NAMES[arm])
                cut = report["summary"][split][arm]["cutoff"]
                chosen = next(item for item in entries if item["cutoff"] == cut)
                axis.scatter(chosen["extra_per_board"], 100 * chosen[hits] / chosen[denom], s=58,
                             facecolors="none", edgecolors=ARM_COLORS[arm], linewidths=1.5)
            axis.grid(alpha=.25)
            axis.set(xlabel="Extra boxes per board", ylabel="Recall (%)", ylim=(-2, 103))
    axes[0, 0].legend(loc="lower right", fontsize=8)
    fig.suptitle("Card localization and review load · rings mark the development-selected settings", fontsize=13)
    fig.savefig(output / "recall-and-extras.png", dpi=155)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    args.out.mkdir(parents=True, exist_ok=True)
    report = json.loads(args.report.read_text(encoding="utf-8"))
    chart(report, args.out)
    print(gallery(report, args.out))


if __name__ == "__main__":
    main()
