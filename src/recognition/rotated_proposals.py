"""Additional native OpenCV proposals for the offline joint scanner."""

import cv2
import numpy as np
from PIL import Image

from detect_cards import _order_points


TARGET = np.float32([[0, 0], [159, 0], [159, 223], [0, 223]])


def overlap_fraction(left, right):
    x, y, w, h = left
    a, b, c, d = right
    intersection = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
    return intersection / min(w * h, c * d)


def rotated_proposals(frame, existing):
    rgb = np.asarray(frame)
    height, width = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), .65)
    closing = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    candidates = []
    for low, high in ((28, 84), (48, 144)):
        edges = cv2.Canny(gray, low, high)
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, closing)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if not .0012 * width * height <= area <= .65 * width * height:
                continue
            _, (a, b), _ = cv2.minAreaRect(contour)
            if min(a, b) < 16 or not .48 <= min(a, b) / max(a, b) <= .88 or area / (a * b) < .72:
                continue
            quad = cv2.approxPolyDP(contour, .026 * cv2.arcLength(contour, True), True)
            if len(quad) != 4 or not cv2.isContourConvex(quad):
                continue
            points = _order_points(quad.reshape(4, 2).astype(np.float32), np)
            if np.linalg.norm(points[0] - points[1]) > np.linalg.norm(points[0] - points[3]):
                points = np.roll(points, -1, axis=0)
            x, y, w, h = cv2.boundingRect(points)
            candidates.append((area / (a * b), (x / width, y / height, w / width, h / height), points))
    accepted = [item["bbox"] for item in existing]
    results = []
    for _, box, points in sorted(candidates, key=lambda item: item[0], reverse=True):
        if any(overlap_fraction(box, prior) >= .74 for prior in accepted):
            continue
        accepted.append(box)
        warp = cv2.getPerspectiveTransform(points, TARGET)
        cropped = cv2.warpPerspective(rgb, warp, (160, 224))
        results.append({"bbox": box, "image": Image.fromarray(cropped), "detected": True})
        if len(results) >= 20:
            break
    return results
