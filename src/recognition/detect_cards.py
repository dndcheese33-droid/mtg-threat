"""Locate card-shaped regions in an image with optional CPU OpenCV."""

from PIL import Image


def _order_points(points, np):
    sums = points.sum(axis=1)
    diffs = np.diff(points, axis=1).reshape(4)
    return np.array(
        [points[np.argmin(sums)], points[np.argmin(diffs)], points[np.argmax(sums)], points[np.argmax(diffs)]],
        dtype="float32",
    )


def _line_quads(gray, edges, cv2, np):
    """Propose cards whose visible long edge survived a broken contour."""
    lines = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(gray)[0]
    if lines is None:
        return []
    height, width = gray.shape
    distances = cv2.distanceTransform(255 - edges, cv2.DIST_L2, 3)
    proposals = []
    for x0, y0, x1, y1 in lines.reshape(-1, 4):
        start = np.float32([x0, y0])
        end = np.float32([x1, y1])
        delta = end - start
        length = np.linalg.norm(delta)
        if not .15 * min(width, height) <= length <= .9 * max(height, width):
            continue
        normal = np.float32([delta[1], -delta[0]]) * .715
        for sign in (-1, 1):
            quad = np.float32([start, end, end + sign * normal, start + sign * normal])
            if (quad < 1).any() or (quad[:, 0] >= width - 1).any() or (quad[:, 1] >= height - 1).any():
                continue
            support = []
            for a, b in zip(quad, np.roll(quad, -1, axis=0)):
                points = np.round(np.linspace(a, b, 24)).astype(int)
                support.append(float((distances[points[:, 1], points[:, 0]] <= max(1.8, length * .018)).mean()))
            if min(support[1:]) < .33 or sum(support) < 2.70:
                continue
            proposals.append((sum(support) + min(.4, length / max(width, height)), quad))
    return [quad for _, quad in sorted(proposals, key=lambda pair: -pair[0])[:25]]


def detect_cards(image):
    """Return cropped PIL images with normalized boxes, using full-frame fallback."""
    image = image.convert("RGB")
    width, height = image.size
    try:
        import cv2
        import numpy as np
    except ImportError:
        return [{"image": image, "bbox": [0.0, 0.0, 1.0, 1.0], "detected": False}]

    rgb = np.asarray(image)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 120)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    raw_contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    # Dark printed borders can close an outline where glare/blur breaks Canny.
    dark = cv2.inRange(gray, 0, 62)
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, kernel)
    dark_contours, _ = cv2.findContours(dark, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = (*contours, *raw_contours, *dark_contours)
    candidates = []
    total_area = width * height
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < total_area * 0.025 or area > total_area * 0.92:
            continue
        perimeter = cv2.arcLength(contour, True)
        polygon = cv2.approxPolyDP(contour, 0.02 * perimeter, True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        x, y, box_width, box_height = cv2.boundingRect(polygon)
        aspect = box_width / max(box_height, 1)
        if area / (box_width * box_height) < .59 or not (0.45 <= aspect <= 0.90 or 1.1 <= aspect <= 2.25):
            continue
        candidates.append((area, polygon.reshape(4, 2)))

    if len(candidates) < 4:
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        light_sleeves = cv2.inRange(hsv, (0, 0, 175), (180, 80, 255))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        light_sleeves = cv2.morphologyEx(
            light_sleeves, cv2.MORPH_CLOSE, kernel, iterations=2
        )
        sleeve_contours, _ = cv2.findContours(
            light_sleeves, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        sleeve_candidates = []
        margin_x, margin_y = max(8, int(width * 0.01)), max(8, int(height * 0.01))
        for contour in sleeve_contours:
            area = cv2.contourArea(contour)
            if area < total_area * 0.002 or area > total_area * 0.10:
                continue
            perimeter = cv2.arcLength(contour, True)
            polygon = cv2.approxPolyDP(contour, 0.025 * perimeter, True)
            if len(polygon) != 4:
                continue
            x, y, box_width, box_height = cv2.boundingRect(polygon)
            aspect = box_width / max(box_height, 1)
            if not 0.35 <= aspect <= 1.5:
                continue
            if (
                x < margin_x or y < margin_y
                or x + box_width > width - margin_x
                or y + box_height > height - margin_y
            ):
                continue
            sleeve_candidates.append((area, polygon.reshape(4, 2)))
        if len(sleeve_candidates) >= 4:
            candidates = sleeve_candidates

    found = []
    polygons = [polygon for _, polygon in sorted(candidates, key=lambda pair: -pair[0])]
    polygons.extend(_line_quads(gray, edges, cv2, np))
    for polygon in polygons:
        x, y, box_width, box_height = cv2.boundingRect(polygon)
        def duplicate(previous):
            bx, by, bw, bh = previous["pixel_bbox"]
            overlap_w = max(0, min(x + box_width, bx + bw) - max(x, bx))
            overlap_h = max(0, min(y + box_height, by + bh) - max(y, by))
            return overlap_w * overlap_h > .65 * min(box_width * box_height, bw * bh)
        if any(map(duplicate, found)):
            continue
        points = _order_points(polygon.astype("float32"), np)
        out_width = np.linalg.norm(points[0] - points[1])
        out_height = np.linalg.norm(points[0] - points[3])
        if out_width > out_height:
            points = np.roll(points, -1, axis=0)
        target = np.float32([[0, 0], [159, 0], [159, 223], [0, 223]])
        warped = cv2.warpPerspective(rgb, cv2.getPerspectiveTransform(points, target), (160, 224))
        bbox = [x / width, y / height, box_width / width, box_height / height]
        found.append({"image": Image.fromarray(warped), "bbox": bbox, "pixel_bbox": (x, y, box_width, box_height), "detected": True})
        if len(found) >= 20:
            break
    if not found:
        return [{"image": image, "bbox": [0.0, 0.0, 1.0, 1.0], "detected": False}]
    for item in found:
        del item["pixel_bbox"]
    return found
