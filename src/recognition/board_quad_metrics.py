"""One-to-one localization, crop recognition and count metrics for board replays."""

from collections import Counter
from dataclasses import dataclass
import json

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from benchmark_board_photo_boxes import mostly_inside, normalized_labels
from board_quad_recovery import polygon_iou


FULL_VISIBILITY = .65
MIN_VISIBILITY = .08
FULL_IOU = .50
TIGHT_IOU = .70
VISIBLE_IOU = .40
IDENTITY_IOU = .35
GROUPS = ("distant", "tapped", "dark sleeve", "light sleeve", "attachment", "pile")


def rectangle(box):
    x, y, w, h = box
    return [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]


def polygon(prediction, size, visible=False):
    points = prediction.get("visible_polygon") if visible else None
    return np.float32(points or prediction.get("quad") or rectangle(prediction["bounds"])) * size


def eligible(label):
    return label.get("evaluation", True) and label["visibility"] >= MIN_VISIBILITY


def full_card(label):
    return eligible(label) and label["visibility"] >= FULL_VISIBILITY and not label.get("partial")


def visible_region(label):
    return eligible(label) and (not full_card(label) or
                                label["visibility"] < .90 and bool({"attachment", "pile"} & set(label["tags"])))


def assigned(matrix, minimum):
    if not matrix.size:
        return []
    # Maximize count first and overlap second, independently of prediction order or identity.
    valid = matrix >= minimum
    cost = np.where(valid, -matrix - min(matrix.shape) - 1, 0.)
    left, right = linear_sum_assignment(cost)
    return [(int(i), int(j), float(matrix[i, j])) for i, j in zip(left, right, strict=True) if valid[i, j]]


@dataclass
class Mask:
    x: int
    y: int
    pixels: np.ndarray
    area: int


def raster(polygons, size):
    points = [point for polygon in polygons for point in polygon["outer"]]
    if not points:
        return None
    xmin, ymin = np.maximum(0, np.floor(np.min(points, axis=0))).astype(int)
    xmax, ymax = np.minimum(size, np.ceil(np.max(points, axis=0)) + 1).astype(int)
    if xmax <= xmin or ymax <= ymin:
        return None
    data = np.zeros((ymax-ymin, xmax-xmin), dtype=np.uint8)
    for region in polygons:
        outer = np.rint(np.asarray(region["outer"]) - [xmin, ymin]).astype(np.int32)
        cv2.fillPoly(data, [outer], 1)
        for hole in region.get("holes", []):
            points = np.rint(np.asarray(hole) - [xmin, ymin]).astype(np.int32)
            cv2.fillPoly(data, [points], 0)
    return Mask(xmin, ymin, data, cv2.countNonZero(data))


def mask_iou(a, b):
    if a is None or b is None:
        return 0.
    x, y = max(a.x, b.x), max(a.y, b.y)
    right = min(a.x + a.pixels.shape[1], b.x + b.pixels.shape[1])
    bottom = min(a.y + a.pixels.shape[0], b.y + b.pixels.shape[0])
    if x >= right or y >= bottom:
        return 0.
    common = np.count_nonzero(a.pixels[y-a.y:bottom-a.y, x-a.x:right-a.x] &
                              b.pixels[y-b.y:bottom-b.y, x-b.x:right-b.x])
    return common / max(1, a.area + b.area - common)


def visible_mask(label, size):
    shapes = label.get("visible_polygons")
    return raster(shapes or [{"outer": label["quad"]}], size)


def pairwise(labels, predictions, size):
    quads = [polygon(item, size) for item in predictions]
    regions = [raster([{"outer": polygon(item, size, visible=True)}], size) for item in predictions]
    full = np.zeros((len(labels), len(predictions)))
    visible = np.zeros_like(full)
    for i, label in enumerate(labels):
        mask = visible_mask(label, size) if not full_card(label) or visible_region(label) else None
        for j, quad in enumerate(quads):
            if not label.get("partial"):
                full[i, j] = polygon_iou(label["quad"], quad)
            if mask is not None:
                visible[i, j] = mask_iou(mask, regions[j])
    return full, visible


def detection(board, predictions):
    labels = [label for label in board["labels"] if eligible(label)]
    full, visible = pairwise(labels, predictions, board["size"])
    full_indices = [i for i, label in enumerate(labels) if full_card(label)]
    vis_indices = [i for i, label in enumerate(labels) if visible_region(label)]
    whole = full.copy()
    if len(predictions):
        whole[:, [bool(p.get("partial")) for p in predictions]] = 0
    tight = whole.copy()
    if len(predictions):
        tight[:, [not p.get("quad") for p in predictions]] = 0

    def collect(quality, threshold, indices):
        return [{"label": labels[indices[i]]["id"], "box": j, "iou": iou}
                for i, j, iou in assigned(quality[indices], threshold)]

    complete_matches = collect(whole, FULL_IOU, full_indices)
    visible_matches = collect(visible, VISIBLE_IOU, vis_indices)
    tight_matches = collect(tight, TIGHT_IOU, full_indices)
    # Calculate the review budget from a single assignment across all physical cards.
    # For occluded cards with a known full outline, either full or visible support counts.
    quality = np.where(whole >= FULL_IOU, whole, 0.)
    partial = [i for i in range(len(labels)) if i not in full_indices]
    quality[partial] = np.maximum(quality[partial], np.where(visible[partial] >= VISIBLE_IOU, visible[partial], 0.))
    physical = assigned(quality, VISIBLE_IOU)
    used = {j for _, j, _ in physical}
    matched = {i for i, _, _ in physical}
    ignored = [i for i, prediction in enumerate(predictions) if i not in used and any(
        mostly_inside(prediction["bounds"], label) for label in board["ignore"])]
    extras = [i for i in range(len(predictions)) if i not in used and i not in ignored]
    duplicates = [j for j in extras if any(quality[i, j] >= VISIBLE_IOU for i in matched)]
    physical_ids = {labels[i]["id"] for i in matched}
    complete_ids = {row["label"] for row in complete_matches}
    visible_ids = {row["label"] for row in visible_matches}
    groups = {}
    for group in GROUPS:
        entries = [entry for entry in labels if group in entry["tags"]]
        groups[group] = {"physical": len(entries), "physical_matched": sum(e["id"] in physical_ids for e in entries),
                         "full": sum(full_card(e) for e in entries), "full_matched": sum(e["id"] in complete_ids for e in entries),
                         "visible": sum(visible_region(e) for e in entries),
                         "visible_matched": sum(e["id"] in visible_ids for e in entries)}
    return {"full": len(full_indices), "full_matched": len(complete_matches), "tight": len(tight_matches),
            "visible": len(vis_indices), "visible_matched": len(visible_matches), "physical": len(labels),
            "physical_matched": len(physical), "extras": len(extras), "duplicates": len(duplicates),
            "ignored": len(ignored), "full_matches": complete_matches, "tight_matches": tight_matches,
            "visible_matches": visible_matches, "physical_matches": [
                {"label": labels[i]["id"], "box": j, "iou": iou} for i, j, iou in physical],
            "extra_indices": extras, "duplicate_indices": duplicates, "ignored_indices": ignored, "groups": groups}


def archive_boards(source):
    live = source / ".cache/live_scan"
    rows = []
    for manifest in ("photo-geometry-gold.json", "photo-geometry-nexigo-gold.json"):
        path = live / manifest
        if not path.exists():
            continue
        for photo in json.loads(path.read_text(encoding="utf-8"))["photos"]:
            labels = []
            for category in ("complete", "partial"):
                for identifier, *quad in photo[category]:
                    labels.append({"id": identifier, "name": None, "quad": quad, "tags": [],
                                   "visibility": 1. if category == "complete" else .5,
                                   "partial": category == "partial"})
            extras = [np.asarray(row["bounds"]).tolist() for row in normalized_labels(photo, "ignore")]
            rows.append({"id": photo["file"], "file": live / photo["file"], "size": photo["size"], "labels": labels,
                         "exhaustive": True, "ignore": extras, "split": "regression", "session": photo["group"],
                         "profile": "archived photo"})
    imported = source / ".cache/training-scan-imports"
    for key, archive_id in (("35ea8ef5a3441375", "EDHBoard.jpg"), ("bc6e960b7f6b6b86", None)):
        path = imported / key / "labels.json"
        if not path.exists():
            continue
        item = json.loads(path.read_text(encoding="utf-8"))["frames"][0]
        labels = []
        for index, entry in enumerate(item["annotations"]):
            if not (entry["label"] == "confirmed" and entry["name"] and entry["pixel_quad"]):
                continue
            labels.append({"id": f"review-{index:02d}", "name": entry["name"], "quad": entry["pixel_quad"], "tags": [],
                           "visibility": .5 if entry["partial"] else 1., "partial": entry["partial"],
                           "hand_corrected": entry["geometry_reviewed"]})
        row = next((row for row in rows if row["id"] == archive_id), None)
        if row is None:
            row = {"id": "reviewed-phone" if not archive_id else archive_id, "file": path.parent / item["file"],
                   "size": [item["width"], item["height"]], "labels": [], "exhaustive": False, "ignore": [],
                   "split": "regression", "session": key, "profile": "reviewed identity subset"}
            rows.append(row)
        row["identity_labels"] = labels
    export = live / "ityrant-reviewed-scan.txt"
    reviewed = next((row for row in rows if row["id"] == "EDHBoard.jpg"), None)
    if export.exists() and reviewed:
        summary = json.loads(export.read_text(encoding="utf-8"))["summary"]["cards"]
        inventory = Counter()
        for card in summary:
            if card["name"]:
                inventory[card["name"]] += int(card["quantity"])
        reviewed["name_inventory"] = dict(inventory)
    return rows


def identification(board, result):
    labels = [label for label in board.get("identity_labels", board["labels"]) if label.get("name") and eligible(label)]
    full, visible = pairwise(labels, result["regions"], board["size"])
    pairs = assigned(np.maximum(full, visible), IDENTITY_IOU)
    matched = []
    names = {label["id"]: label["name"] for label in labels}
    tags = {label["id"]: label["tags"] for label in labels}
    for i, j, iou in pairs:
        owner = result["regions"][j]["owner"]
        card = result["cards"][owner]
        label = labels[i]["id"]
        matched.append({"label": label, "expected": names[label], "region": j, "card": owner, "iou": iou,
                        "confirmed": card["name"], "displayed": card["name"] or card["guess"],
                        "top": card["candidates"][0]["name"] if card["candidates"] else None})

    def count_rates(items):
        return {"confirmed_correct": sum(item["confirmed"] == item["expected"] for item in items),
                "displayed_correct": sum(item["displayed"] == item["expected"] for item in items),
                "confirmed_wrong": sum(bool(item["confirmed"]) and item["confirmed"] != item["expected"] for item in items),
                "displayed_wrong": sum(bool(item["displayed"]) and item["displayed"] != item["expected"] for item in items),
                "raw_top_correct": sum(item["top"] == item["expected"] for item in items)}

    expected = Counter(names.values())
    inventory = Counter(board.get("name_inventory", expected))
    cards, displayed = Counter(), Counter()
    for card in result["cards"]:
        if card["name"]:
            cards[card["name"]] += card["quantity"]
        if name := card["name"] or card["guess"]:
            displayed[name] += card["quantity"]
    groups = {group: {"labels": sum(group in detail for detail in tags.values()),
                      **count_rates([item for item in matched if group in tags[item["label"]]])} for group in GROUPS}
    complete = board["split"] != "regression"
    return {"labels": len(labels), "summary_copies": sum(inventory.values()),
            "summary_available": complete or "name_inventory" in board,
            "unmatched_labels": [label for label in names if all(label != item["label"] for item in matched)],
            "matches": matched, **count_rates(matched), "groups": groups,
            "quantity_expected": dict(inventory), "quantity_confirmed": dict(cards), "quantity_displayed": dict(displayed),
            "quantity_confirmed_correct": sum((cards & inventory).values()),
            "quantity_displayed_correct": sum((displayed & inventory).values()),
            "extra_confirmed_quantity": sum((cards - inventory).values()) if complete else None,
            "extra_displayed_quantity": sum((displayed - inventory).values()) if complete else None,
            "exact_confirmed_multiset": cards == inventory if complete else None,
            "exact_displayed_multiset": displayed == inventory if complete else None}
