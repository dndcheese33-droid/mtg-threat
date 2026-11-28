"""Locate known prints directly on a board with local artwork features."""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


SIZE = (160, 224)
CARD = np.float32([[0, 0], [159, 0], [159, 223], [0, 223]])
SLEEVE = np.float32([[-7, -7], [166, -7], [166, 230], [-7, 230]])


@dataclass(frozen=True)
class ReferenceFeatures:
    printing: str
    name: str
    gray: np.ndarray
    points: np.ndarray
    descriptors: np.ndarray


def extract(sift, gray, scale=1):
    if scale != 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    keypoints, descriptors = sift.detectAndCompute(gray, None)
    points = np.asarray([keypoint.pt for keypoint in keypoints], dtype=np.float32).reshape(-1, 2)
    if descriptors is None:
        descriptors = np.empty((0, 128), np.float32)
    else:
        np.sqrt(descriptors / np.maximum(descriptors.sum(axis=1, keepdims=True), 1e-7), out=descriptors)
    return points / scale, descriptors


def correspondences(matcher, reference, query):
    if min(len(reference), len(query)) < 2:
        return np.empty((0, 2), np.int32)
    matches = {}
    for first, second in matcher.knnMatch(reference, query, k=2):
        ratio = first.distance / max(second.distance, 1e-7)
        if ratio < .87:
            matches[first.queryIdx, first.trainIdx] = ratio
    for first, second in matcher.knnMatch(query, reference, k=2):
        ratio = first.distance / max(second.distance, 1e-7)
        if ratio < .87:
            key = first.trainIdx, first.queryIdx
            matches[key] = min(matches.get(key, 1.), ratio)
    return np.asarray(sorted(matches, key=matches.get), np.int32).reshape(-1, 2)


def valid_projection(quad, shape):
    height, width = shape
    if not np.all(np.isfinite(quad)) or not cv2.isContourConvex(quad):
        return False
    edges = np.linalg.norm(quad - np.roll(quad, 1, axis=0), axis=1)
    ratio = (edges[1] + edges[3]) / max(1., edges[0] + edges[2])
    area = cv2.contourArea(quad, oriented=True)
    opposite = np.roll(edges, 2)
    return (
        edges.min() >= 19 and edges.max() / edges.min() < 3
        and np.all(edges <= opposite * 1.75)
        and .44 <= ratio <= 1.02 and 420 <= area <= width * height * .72
        and (quad[:, 0] > -width * .28).all() and (quad[:, 0] < width * 1.28).all()
        and (quad[:, 1] > -height * .28).all() and (quad[:, 1] < height * 1.28).all()
    )


def appearance_support(gray, reference_gray, matrix):
    rectified = cv2.warpPerspective(gray, matrix, SIZE, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    rectified = cv2.GaussianBlur(rectified, (5, 5), 1.1)
    reference = cv2.GaussianBlur(reference_gray, (5, 5), 1.1)
    coefficients = []
    for y in (15, 63, 111, 159):
        for x in (9, 57, 105):
            first = rectified[y:y + 45, x:x + 45]
            second = reference[y:y + 45, x:x + 45]
            if min(first.std(), second.std()) >= 5:
                coefficients.append(float(cv2.matchTemplate(first, second, cv2.TM_CCOEFF_NORMED)[0, 0]))
    coefficients.sort(reverse=True)
    return sum(coefficients[:6]) / 6


def verify_model(gray, reference, source, target, model, mask, minimum_appearance):
    if model is None or mask is None:
        return None
    if model.shape == (2, 3):
        model = np.vstack((model, [0., 0., 1.]))
    inliers = mask.ravel() != 0
    verified = source[inliers]
    support = len(np.unique(target[inliers], axis=0))
    if support < 5 or cv2.contourArea(cv2.convexHull(verified)) < 480:
        return None
    quad = cv2.perspectiveTransform(CARD[None], model)[0]
    if not valid_projection(quad, gray.shape):
        return None
    correlation = appearance_support(gray, reference.gray, model)
    if correlation < minimum_appearance:
        return None
    sleeve = cv2.perspectiveTransform(SLEEVE[None], model)[0]
    box = normalized_bbox(sleeve, gray.shape)
    if box is None:
        return None
    return {
        "bbox": box, "quad": quad, "printing": reference.printing, "name": reference.name,
        "support": support, "appearance": correlation,
        "score": correlation + .04 * min(support, 18),
    }


def normalized_bbox(quad, shape):
    height, width = shape
    left, top = np.maximum(quad.min(axis=0), [0, 0])
    right, bottom = np.minimum(quad.max(axis=0) + 1, [width, height])
    if left >= right or top >= bottom:
        return None
    return tuple(map(float, (left / width, top / height, (right - left) / width, (bottom - top) / height)))


def duplicate(left, right, same_print=False):
    # Comparing the quadrilaterals preserves adjacent tapped or overlapping cards.
    first_area = cv2.contourArea(left)
    second_area = cv2.contourArea(right)
    overlap, _ = cv2.intersectConvexConvex(left, right)
    return (overlap > .51 * (first_area + second_area - overlap)
            or same_print and overlap > .78 * min(first_area, second_area))


class FeatureBoardLocator:
    """Predict card identities and quadrilaterals from RGB pixels and a reference gallery."""

    def __init__(self, records, *, variants=(0, 1.7, 3.2, 5.5), query_scales=(1, 2),
                 appearance_floor=0., suppress_nested_names=False):
        self.references = []
        self.query_scales = tuple(query_scales)
        self.homography_floor = max(.54, appearance_floor)
        self.affine_floor = max(.58, appearance_floor)
        self.suppress_nested_names = suppress_nested_names
        self.sift = cv2.SIFT_create(nfeatures=2600, contrastThreshold=.012, edgeThreshold=12, sigma=1.25)
        self.matcher = cv2.BFMatcher(cv2.NORM_L2)
        for printing, name, *_, path in records:
            with Image.open(Path(path)) as image:
                gray = cv2.resize(np.array(image.convert("L")), SIZE, interpolation=cv2.INTER_AREA)
            for sigma in variants:
                softened = cv2.GaussianBlur(gray, (0, 0), sigma) if sigma else gray
                points, descriptors = extract(self.sift, softened)
                if len(points) >= 4:
                    self.references.append(ReferenceFeatures(printing, name, softened, points, descriptors))

    def hypotheses(self, board):
        rgb = np.asarray(board)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        hypotheses = []
        scales = (*self.query_scales, 3) if min(gray.shape) <= 275 and 3 not in self.query_scales else self.query_scales
        for scale in scales:
            points, features = extract(self.sift, gray, scale)
            for reference in self.references:
                matches = correspondences(self.matcher, reference.descriptors, features)
                if len(matches) < 5:
                    continue
                source = reference.points[matches[:, 0]]
                target = points[matches[:, 1]]
                model, mask = cv2.findHomography(source, target, cv2.USAC_MAGSAC, 3, maxIters=1000)
                prediction = verify_model(gray, reference, source, target, model, mask, self.homography_floor)
                if prediction is not None:
                    hypotheses.append(prediction)
                    if prediction["appearance"] >= .8 and prediction["support"] >= 8:
                        continue
                for estimate in (cv2.estimateAffine2D, cv2.estimateAffinePartial2D):
                    model, mask = estimate(source, target, ransacReprojThreshold=3., maxIters=800)
                    prediction = verify_model(gray, reference, source, target, model, mask, self.affine_floor)
                    if prediction is not None:
                        hypotheses.append(prediction)
        return sorted(hypotheses, key=lambda item: item["score"], reverse=True)

    def locate(self, board):
        predictions = []
        for item in self.hypotheses(board):
            if any(duplicate(item["quad"], other["quad"],
                             item["printing"] == other["printing"] or
                             self.suppress_nested_names and item["name"] == other["name"])
                   for other in predictions):
                continue
            item["image"] = Image.fromarray(cv2.warpPerspective(
                np.asarray(board), cv2.getPerspectiveTransform(item["quad"], CARD), SIZE))
            predictions.append(item)
        return predictions
