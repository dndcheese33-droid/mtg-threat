"""Locate card-shaped regions in an image with optional CPU OpenCV."""

from PIL import Image


def _order_points(points, np):
    sums = points.sum(axis=1)
    diffs = np.diff(points, axis=1).reshape(4)
    return np.array(
        [points[np.argmin(sums)], points[np.argmin(diffs)], points[np.argmax(sums)], points[np.argmax(diffs)]],
        dtype="float32",
    )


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
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    total_area = width * height
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < total_area * 0.025 or area > total_area * 0.92:
            continue
        perimeter = cv2.arcLength(contour, True)
        polygon = cv2.approxPolyDP(contour, 0.02 * perimeter, True)
        if len(polygon) != 4:
            continue
        x, y, box_width, box_height = cv2.boundingRect(polygon)
        aspect = box_width / max(box_height, 1)
        if not (0.45 <= aspect <= 0.90 or 1.1 <= aspect <= 2.25):
            continue
        if any(cv2.contourArea(previous) >= area * 0.8 and cv2.boundingRect(previous)[0] <= x and cv2.boundingRect(previous)[1] <= y for previous in candidates):
            continue
        candidates.append(contour)

    found = []
    for contour in sorted(candidates, key=cv2.contourArea, reverse=True):
        x, y, box_width, box_height = cv2.boundingRect(contour)
        if any(
            x < bx + bw * 0.8 and bx < x + box_width * 0.8
            and y < by + bh * 0.8 and by < y + box_height * 0.8
            for bx, by, bw, bh in (item["pixel_bbox"] for item in found)
        ):
            continue
        polygon = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        points = _order_points(polygon.reshape(4, 2).astype("float32"), np)
        out_width = max(1, int(max(np.linalg.norm(points[0] - points[1]), np.linalg.norm(points[2] - points[3]))))
        out_height = max(1, int(max(np.linalg.norm(points[0] - points[3]), np.linalg.norm(points[1] - points[2]))))
        target = np.array([[0, 0], [out_width - 1, 0], [out_width - 1, out_height - 1], [0, out_height - 1]], dtype="float32")
        warped = cv2.warpPerspective(rgb, cv2.getPerspectiveTransform(points, target), (out_width, out_height))
        bbox = [x / width, y / height, box_width / width, box_height / height]
        found.append({"image": Image.fromarray(warped), "bbox": bbox, "pixel_bbox": (x, y, box_width, box_height), "detected": True})
        if len(found) >= 20:
            break
    if not found:
        return [{"image": image, "bbox": [0.0, 0.0, 1.0, 1.0], "detected": False}]
    for item in found:
        del item["pixel_bbox"]
    return found
