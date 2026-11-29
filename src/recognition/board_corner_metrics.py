"""Score physical card quadrilaterals by their four original-image corner positions."""

import numpy as np

from board_quad_metrics import assigned, eligible


TOLERANCES = (.05, .10, .20)


def ordered_pair(truth, estimate):
    """Align cyclic vertex order without changing the predicted points."""
    choices = [np.roll(points, shift, axis=0) for points in (estimate, estimate[::-1]) for shift in range(4)]
    errors = [np.linalg.norm(truth-points, axis=1) for points in choices]
    return min(errors, key=lambda error: (np.mean(error**2), max(error)))


def quad_for(box, size):
    raw = box.get("full_quad") or (None if box.get("partial") else box.get("quad"))
    if raw is None:
        return None
    quad = np.asarray(raw, dtype=float)*size
    if quad.shape != (4, 2) or not np.isfinite(quad).all():
        return None
    return quad


def score_frame(frame, boxes):
    size = np.asarray(frame["size"], dtype=float)
    # Real partial-region annotations describe exposed strips, not hidden physical corners.
    labels = [label for label in frame["labels"] if eligible(label) and not label.get("partial") and label.get("quad")]
    predictions = [(i, quad) for i, box in enumerate(boxes) if (quad := quad_for(box, size)) is not None]
    strengths = np.zeros((len(labels), len(predictions)))
    details = {}
    rows = []
    for i, label in enumerate(labels):
        truth = np.asarray(label["quad"], dtype=float)
        edges = np.linalg.norm(np.roll(truth, -1, axis=0)-truth, axis=1)
        short = max(1., min(float(np.mean(edges[::2])), float(np.mean(edges[1::2]))))
        inside = (truth >= 0).all(axis=1) & (truth < size).all(axis=1)
        visible = label.get("corner_visibility")
        status = [("outside" if not inside[j] else "visible" if visible[j] else "occluded") if visible is not None
                  else "unlabeled" for j in range(4)]
        rows.append({"id": label["id"], "tags": label["tags"], "corner_status": status, "box": None,
                     "error_px": None, "error_fraction": None})
        for j, (box, points) in enumerate(predictions):
            if np.linalg.norm(np.mean(points-truth, axis=0)) > .65*short:
                continue
            errors = ordered_pair(truth, points)
            rms = float(np.sqrt(np.mean((errors/short)**2)))
            if rms <= .65:
                strengths[i, j] = 1-rms
                details[i, j] = box, errors.tolist(), (errors/short).tolist()
    for i, j, _ in assigned(strengths, .35):
        box, pixels, fraction = details[i, j]
        rows[i].update(box=box, error_px=pixels, error_fraction=fraction)
    return {"labels": rows, "proposals_without_full_quad": len(boxes)-len(predictions),
            "unassociated_full_quad_proposals": len(predictions)-sum(row["box"] is not None for row in rows)}


def aggregate(rows):
    metrics = {}
    partitions = {"all": rows, "occluded": [r for r in rows if "occluded" in r["corner_status"]],
                  "all_visible": [r for r in rows if all(value == "visible" for value in r["corner_status"])]}
    for name, subset in partitions.items():
        matched = [r for r in subset if r["error_fraction"] is not None]
        metrics[name] = {"cards": len(subset), "associated": len(matched), "passes": {
            str(t): sum(max(r["error_fraction"]) <= t for r in matched) for t in TOLERANCES}}
    metrics["corners"] = {}
    for kind in ("visible", "occluded", "outside", "unlabeled"):
        all_corners = [(row, i) for row in rows for i, value in enumerate(row["corner_status"]) if value == kind]
        measured = [(row["error_px"][i], row["error_fraction"][i]) for row, i in all_corners
                    if row["error_px"] is not None]
        metrics["corners"][kind] = {"count": len(all_corners), "associated": len(measured),
                                    "pass_10pct": sum(fraction <= .10 for _, fraction in measured)}
        if measured:
            pixels, fractions = zip(*measured, strict=True)
            metrics["corners"][kind].update(median_px=float(np.median(pixels)),
                p95_px=float(np.percentile(pixels,95)), median_fraction=float(np.median(fractions)))
    return metrics
