"""Generate card quads from contour and line evidence for offline evaluation."""

from itertools import combinations

import cv2
import numpy as np
from PIL import Image


_TARGET = np.float32(((0, 0), (159, 0), (159, 223), (0, 223)))
_CLOSE = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
_SAMPLES = np.linspace(.06, .94, 24, dtype=np.float32)[None, None, :, None]


def _contours(gray, edges, minimum_area, maximum_area):
    masks = [edges, cv2.morphologyEx(edges, cv2.MORPH_CLOSE, _CLOSE)]
    for limit in (42, 72, 110, 154, 193, 220):
        _, mask = cv2.threshold(gray, limit, 255, cv2.THRESH_BINARY)
        masks.append(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, _CLOSE))
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if not minimum_area <= area <= maximum_area:
                continue
            rect = cv2.minAreaRect(contour)
            short, long = sorted(rect[1])
            if short < 12 or not .42 <= short / long <= .93 or area < .54 * short * long:
                continue
            perimeter = cv2.arcLength(contour, True)
            for epsilon in (.017, .032, .05):
                approx = cv2.approxPolyDP(contour, perimeter * epsilon, True)
                if len(approx) == 4 and cv2.isContourConvex(approx):
                    yield approx.reshape(4, 2)
            if area > .75 * short * long:
                yield cv2.boxPoints(rect)


def _segments(gray, short_side):
    """Keep long evidence in two contrast views."""
    length_floor = max(14, .047 * short_side)
    clahe = cv2.createCLAHE(clipLimit=2., tileGridSize=(8, 8))
    detector = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    selected = []
    for source in (gray, clahe.apply(gray)):
        lines = detector.detect(source)[0]
        if lines is None:
            continue
        points = lines.reshape(-1, 2, 2)
        lengths = np.linalg.norm(points[:, 1] - points[:, 0], axis=1)
        best = np.argsort(-lengths, kind="stable")[:85]
        best = best[(lengths[best] >= length_floor) & (lengths[best] <= 1.03 * short_side)]
        selected.append(points[best])
    return np.concatenate(selected) if selected else np.empty((0, 2, 2), dtype=np.float32)


def _line_hypotheses(lines):
    if not len(lines):
        return np.empty((0, 4, 2), np.float32)
    start, end = lines[:, 0], lines[:, 1]
    vector = end - start
    length = np.linalg.norm(vector, axis=1)
    unit = vector / length[:, None]
    results = []
    # A visible side can be the long or the short edge of a partly covered card.
    perpendicular = vector[:, [1, 0]] * np.float32((-1, 1))
    for ratio in (.59, .72, .84, 1.20, 1.39, 1.65):
        for sign in (1, -1):
            offset = perpendicular * (ratio * sign)
            results.append(np.stack((start, end, end + offset, start + offset), axis=1))

    # Nearby endpoints on approximately perpendicular segments give two sides.
    cosine = np.abs(unit @ unit.T)
    short = np.minimum(length[:, None], length[None, :])
    long = np.maximum(length[:, None], length[None, :])
    pair_ok = np.triu((cosine < .40) & (short / long >= .40) & (short / long <= .97), k=1)
    for left_endpoint in (0, 1):
        p = lines[:, left_endpoint]
        for right_endpoint in (0, 1):
            q = lines[:, right_endpoint]
            d = p[:, None] - q[None, :]
            gap = np.einsum("ijk,ijk->ij", d, d)
            near = (3 + .16 * short) ** 2
            left, right = np.where(pair_ok & (gap < near))
            if not len(left):
                continue
            corner, a, b = (p[left] + q[right]) * .5, lines[left, 1 - left_endpoint], lines[right, 1 - right_endpoint]
            results.append(np.stack((corner, a, a + b - corner, b), axis=1))
    return np.concatenate(results).astype(np.float32)


def _ordered(points):
    center = points.mean(axis=1, keepdims=True)
    offset = points - center
    angles = np.arctan2(offset[:, :, 1], offset[:, :, 0])
    points = np.take_along_axis(points, np.argsort(angles, axis=1)[:, :, None], axis=1)
    order = (np.argmin(points.sum(axis=2), axis=1)[:, None] + np.arange(4)) % 4
    points = np.take_along_axis(points, order[:, :, None], axis=1)
    lengths = np.linalg.norm(np.roll(points, -1, axis=1) - points, axis=2)
    swap = lengths[:, 0] + lengths[:, 2] > lengths[:, 1] + lengths[:, 3]
    points[swap] = np.roll(points[swap], -1, axis=1)
    lengths[swap] = np.roll(lengths[swap], -1, axis=1)
    return points, lengths


def _read(image, coordinates):
    height, width = image.shape[:2]
    x = np.clip(np.rint(coordinates[..., 0]).astype(np.int32), 0, width - 1)
    y = np.clip(np.rint(coordinates[..., 1]).astype(np.int32), 0, height - 1)
    return image[y, x]


def _evidence(points, lengths, edges, rgb):
    """Score perimeter coverage and outside/inside contrast."""
    next_points = np.roll(points, -1, axis=1)
    vectors = next_points - points
    sample = points[:, :, None, :] + _SAMPLES * vectors[:, :, None, :]
    distance = cv2.distanceTransform(255 - edges, cv2.DIST_L2, 3)
    span = np.clip(lengths.min(axis=1) * .027, 1.7, 5.)
    support = np.mean(_read(distance, sample) <= span[:, None, None], axis=2)
    normal = vectors[..., [1, 0]] * np.float32((-1, 1)) / lengths[:, :, None]
    ring = (normal * np.clip(lengths.mean(axis=1) * .04, 2., 8.)[:, None, None])[:, :, None, :]
    inside = _read(rgb, sample + ring).astype(np.float32)
    outside = _read(rgb, sample - ring).astype(np.float32)
    contrast = np.mean(np.minimum(np.abs(inside - outside).mean(axis=3) / 36., 1.), axis=2)
    mean_support = support.mean(axis=1)
    strongest = np.sort(support, axis=1)[:, 1:].mean(axis=1)
    scores = .38 * mean_support + .34 * strongest + .28 * contrast.mean(axis=1)
    features = np.column_stack((np.sort(support, axis=1), np.sort(contrast, axis=1)))
    return scores, strongest, features


def _overlap(box, other):
    a, b, c, d = other
    x, y, w, h = box
    overlap = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
    return overlap / max(1e-9, w * h + c * d - overlap)


def geometry_proposals(frame, existing=(), *, limit=40, min_evidence=.43, max_side=1280):
    """Return supplemental PIL crops, normalized boxes, source quads and scores.

    No identities or frame annotations are used. The calling verifier should
    confirm proposals before using them as final detections.
    """
    original = np.asarray(frame.convert("RGB"))
    height, width = original.shape[:2]
    if min(width, height) < 24 or limit <= 0:
        return []
    scale = min(1., max_side / max(height, width))
    rgb = cv2.resize(original, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else original
    h, w = rgb.shape[:2]
    source_scale = np.float32((width / w, height / h))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    blurred = cv2.GaussianBlur(gray, (3, 3), .55)
    low_edges = cv2.Canny(blurred, 18, 55)
    high_edges = cv2.Canny(blurred, 38, 114)
    area = h * w
    contour_candidates = list(_contours(blurred, high_edges, max(180., area * .0008), area * .66))
    line_candidates = _line_hypotheses(_segments(blurred, min(h, w)))
    candidates = np.concatenate((np.float32(contour_candidates).reshape(-1, 4, 2), line_candidates))
    if not len(candidates):
        return []
    candidates, lengths = _ordered(candidates)
    ends = np.roll(candidates, -1, axis=1)
    polygon_areas = np.sum(candidates[..., 0] * ends[..., 1] - candidates[..., 1] * ends[..., 0], axis=1) * .5
    aspect = (lengths[:, 0] + lengths[:, 2]) / np.maximum(1., lengths[:, 1] + lengths[:, 3])
    extent = np.float32((w - 1, h - 1))
    margin = extent * .08
    inside = ((candidates >= -margin) & (candidates <= extent + margin)).all(axis=(1, 2))
    keep = (inside & (polygon_areas >= max(155., area * .0007)) & (polygon_areas <= .74 * area)
            & (aspect >= .42) & (aspect <= .97) & (lengths.min(axis=1) >= 11))
    candidates, lengths = candidates[keep], lengths[keep]
    if not len(candidates):
        return []
    score, supported, evidence = _evidence(candidates, lengths, low_edges, rgb)
    kept_boxes = [item["bbox"] for item in existing]
    found = []
    for i in np.argsort(-score, kind="stable"):
        if score[i] < min_evidence:
            break
        if supported[i] < .47:
            continue
        corners = candidates[i] * source_scale
        lo, hi = np.clip(corners.min(axis=0), 0, (width, height)), np.clip(corners.max(axis=0), 0, (width, height))
        x, y = lo / (width, height)
        bw, bh = (hi - lo) / (width, height)
        box = (float(x), float(y), float(bw), float(bh))
        if any(_overlap(box, other) > .74 for other in kept_boxes):
            continue
        kept_boxes.append(box)
        transform = cv2.getPerspectiveTransform(corners, _TARGET)
        crop = cv2.warpPerspective(original, transform, (160, 224), borderMode=cv2.BORDER_REPLICATE)
        found.append({"detected": True, "bbox": box, "quad": corners.tolist(),
                      "geometry_score": float(score[i]), "edge_evidence": evidence[i].tolist(),
                      "image": Image.fromarray(crop)})
        if len(found) >= limit:
            break
    return found
