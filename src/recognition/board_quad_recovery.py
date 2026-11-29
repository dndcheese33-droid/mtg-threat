"""Recover additional card crops using a metric table plane and original-image edges."""

import cv2
import numpy as np
from scipy.optimize import least_squares

from board_quad_scenes import CARD_ASPECT, project


SQUARE = np.float32([[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5]])
MIN_DEPTH = .23
MAX_DEPTH = 2.8


def from_quad(quad, extent, **details):
    points = reorder(quad) / extent
    low, high = points.min(axis=0), points.max(axis=0)
    return {"quad": points.tolist(), "bounds": np.r_[low, high-low].tolist(), **details}


def reorder(quad):
    """Clockwise in image coordinates, starting at the upper-left-most corner."""
    quad = np.asarray(quad, dtype=np.float32)
    if cv2.contourArea(quad, oriented=True) < 0:
        quad = quad[::-1]
    return np.roll(quad, -int(np.argmin(quad.sum(axis=1))), axis=0)


def polygon_iou(a, b):
    a, b = (cv2.convexHull(np.asarray(points, np.float32)) for points in (a, b))
    if len(a) < 3 or len(b) < 3:
        return 0.
    # OpenCV polygon intersections are more stable in pixel-like units.
    overlap, _ = cv2.intersectConvexConvex(a, b)
    return min(1., float(max(0., overlap) / max(1e-10, cv2.contourArea(a) + cv2.contourArea(b) - overlap)))


def edge_evidence(gray):
    smooth = cv2.GaussianBlur(gray, (3, 3), .55)
    dx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3) / 4
    dy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3) / 4
    return smooth, dx, dy


def border_scores(quads, evidence):
    """Measure directional edge support for each side in native photo pixels."""
    if not len(quads):
        return np.empty((0, 4))
    # Bound scratch memory on large photos with thousands of line hypotheses.
    return np.concatenate([score_border_batch(quads[start:start+192], evidence)
                           for start in range(0, len(quads), 192)])


def score_border_batch(quads, evidence):
    _, dx, dy = evidence
    next_corner = np.roll(quads, -1, axis=1)
    delta = next_corner - quads
    length = np.linalg.norm(delta, axis=-1)
    direction = delta / np.maximum(1., length[..., None])
    normal = direction[..., [1, 0]] * np.float32([-1., 1.])
    sample = quads[:, :, None] + delta[:, :, None] * np.linspace(.10, .90, 16, dtype=np.float32)[None, None, :, None]
    radius = np.clip(.035 * length, 1.3, 4.)
    points = sample[..., None, :] + normal[:, :, None, None] * radius[:, :, None, None, None] * np.linspace(
        -1, 1, 7, dtype=np.float32)[None, None, None, :, None]
    x, y = np.rint(points).astype(np.int32).transpose(4, 0, 1, 2, 3)
    valid = (x >= 2) & (y >= 2) & (x < dx.shape[1] - 2) & (y < dx.shape[0] - 2)
    x, y = x.clip(0, dx.shape[1] - 1), y.clip(0, dx.shape[0] - 1)
    contrast = np.abs(dx[y, x] * normal[:, :, None, None, 0] + dy[y, x] * normal[:, :, None, None, 1])
    peaks = np.where(valid, contrast, 0).max(axis=-1)
    return np.clip((peaks - 6) / 24, 0, 1).mean(axis=-1)


def metrics(quads):
    vector = np.roll(quads, -1, axis=1) - quads
    lengths = np.maximum(1e-6, np.linalg.norm(vector, axis=-1))
    average = (lengths[:, :2] + lengths[:, 2:]) * .5
    short, long = average.min(axis=1), average.max(axis=1)
    unit = vector / lengths[..., None]
    angle = (unit * np.roll(unit, -1, axis=1)).sum(axis=-1)
    parallel = (unit[:, :2] + unit[:, 2:]).reshape(-1, 4)
    return short, np.log(long / short / CARD_ASPECT), angle, parallel


def fit_plane(quads, extent):
    """Fit each rectangle hypothesis to all anchors, then refine the best shared metric."""
    if len(quads) < 3:
        return None
    scale = max(extent)
    center = extent / 2
    normalized = (quads - center) / scale
    def plausible(matrix):
        return np.isfinite(matrix).all() and np.linalg.norm(matrix[2, :2]) < 16

    def inliers(matrix):
        depth = normalized @ matrix[2, :2] + matrix[2, 2]
        valid = ((depth >= MIN_DEPTH) & (depth <= MAX_DEPTH)).all(axis=1)
        mapped = project(normalized.reshape(-1, 2), matrix).reshape(-1, 4, 2)
        sizes, ratio, angle, parallel = metrics(mapped)
        good = valid & (np.abs(ratio) < .27) & (np.abs(angle).max(axis=1) < .25) & (np.abs(parallel).max(axis=1) < .27)
        if good.any():
            good &= np.abs(np.log(sizes / np.median(sizes[good]))) < .28
        error = np.abs(ratio) + np.abs(angle).mean(axis=1) + np.abs(parallel).mean(axis=1)
        return good, sizes, float(error[good].mean()) if good.any() else 1.

    best = None
    for quad in normalized:
        for ratio in ((1, CARD_ASPECT), (CARD_ASPECT, 1)):
            candidate = cv2.getPerspectiveTransform(np.float32(quad), np.float32(SQUARE * ratio))
            if not plausible(candidate):
                continue
            good, _, error = inliers(candidate)
            key = (int(good.sum()), -error)
            if best is None or key > best[0]:
                best = key, candidate, good
    if best is None or best[0][0] < 3:
        return None
    _, seed, good = best
    if np.linalg.norm(np.ptp(normalized[good].mean(axis=1), axis=0)) < .19:
        return None
    used = normalized[good]

    def perturb(values):
        a, b, c, d = values
        matrix = np.array([[np.exp(a), b, 0.], [0., np.exp(-a), 0.], [c, d, 1.]]) @ seed
        return matrix / matrix[2, 2]

    def error(values):
        mapped = project(used.reshape(-1, 2), perturb(values)).reshape(-1, 4, 2)
        sizes, ratio, angle, parallel = metrics(mapped)
        return np.r_[np.log(sizes / np.median(sizes)), ratio, angle.ravel(), parallel.ravel()]

    refined = perturb(least_squares(error, np.zeros(4), bounds=(-.18, .18), loss="soft_l1",
                                    diff_step=.002, max_nfev=30).x)
    if plausible(refined) and inliers(refined)[0].sum() >= good.sum():
        seed = refined
    good, widths, _ = inliers(seed)
    width = np.median(widths[good])
    if not np.isfinite(width) or width <= 0:
        return None
    image_normalizer = np.array([[1/scale, 0, -center[0]/scale], [0, 1/scale, -center[1]/scale], [0, 0, 1.]])
    seed[:2] /= width
    return seed @ image_normalizer, int(good.sum())


def plane_depth(points, plane):
    return points @ plane[2, :2] + plane[2, 2]


def search_domain(plane, extent):
    """Clip the image to the usable side of the horizon before rectification."""
    width, height = extent
    outline = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    for sign, limit in ((1, MIN_DEPTH), (-1, MAX_DEPTH)):
        depth = sign * (plane_depth(outline, plane) - limit)
        points = []
        for i, point in enumerate(outline):
            p, q = depth[i-1], depth[i]
            if (p >= 0) != (q >= 0):
                points.append(outline[i-1] + (point - outline[i-1]) * p / (p-q))
            if q >= 0:
                points.append(point)
        outline = np.float32(points)
        if len(outline) < 3:
            return None
    return outline


def contour_quads(edges, plane):
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        if len(contour) < 5 or cv2.contourArea(contour) < 35:
            continue
        pixels = contour[:, 0]
        depth = plane_depth(pixels, plane)
        if depth.min() < MIN_DEPTH or depth.max() > MAX_DEPTH:
            continue
        points = project(pixels, plane)
        if not .45 <= cv2.contourArea(points) <= 3.:
            continue
        for fraction in (.018, .037):
            quad = cv2.approxPolyDP(points, fraction * cv2.arcLength(points, True), True)
            if len(quad) == 4 and cv2.isContourConvex(quad):
                yield quad[:, 0], True
                break
        yield cv2.boxPoints(cv2.minAreaRect(points)), False


def line_quads(gray, plane, extent):
    domain = search_domain(plane, extent)
    if domain is None:
        return
    outline = project(domain, plane)
    start, stop = outline.min(axis=0), outline.max(axis=0)
    scale = min(112., 1700. / max(stop - start))
    if scale < 28:
        return
    normalized = np.array([[scale, 0, -start[0]*scale], [0, scale, -start[1]*scale], [0, 0, 1.]])
    warp = cv2.warpPerspective(gray, normalized @ plane, tuple(np.ceil((stop-start)*scale).astype(int)))
    edges = cv2.Canny(warp, 24, 71)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, max(12, round(.28 * scale)),
                           minLineLength=max(14, round(.49 * scale)), maxLineGap=max(2, round(.08 * scale)))
    if lines is None:
        return
    ordered = sorted((line / scale + start for line in lines.reshape(-1, 2, 2)),
                     key=lambda line: -np.linalg.norm(line[0] - line[1]))
    for a, b in ordered[:150]:
        delta = b - a
        length = np.linalg.norm(delta)
        if length > 1.8:
            continue
        unit = delta / length
        normal = unit[[1, 0]] * [-1, 1]
        for along, across in ((1., CARD_ASPECT), (CARD_ASPECT, 1.)):
            if not .51 * along <= length <= 1.19 * along:
                continue
            for width in (.88, 1., 1.12):
                span = along * width
                gap = max(0., span - length)
                shifts = (-gap/2, 0., gap/2) if gap > .13 else (0.,)
                for shift in shifts:
                    center = (a+b)/2 + unit*shift
                    left, right = center - unit*span/2, center + unit*span/2
                    for sign in (-1, 1):
                        side = normal * width * across * sign
                        yield reorder([left, right, right + side, left + side]), False


def pixel_quads(predictions, extent):
    return [np.float32(box["quad"]) * extent for box in predictions if box.get("quad") and not box.get("partial")]


def similar(candidate, previous):
    delta = np.linalg.norm(candidate.mean(axis=0) - previous.mean(axis=0))
    if delta > .25 * np.sqrt(max(1., min(cv2.contourArea(candidate), cv2.contourArea(previous)))):
        return False
    return polygon_iou(candidate, previous) > .64


def recover(image, baseline):
    """Return scored additions plus diagnostics. The caller keeps the baseline intact."""
    extent = np.float32(image.shape[1::-1])
    shape = tuple(extent.astype(int))
    candidates = pixel_quads(baseline, extent)
    if len(candidates) < 3:
        return [], {"anchors": 0, "fallback": "fewer than three quadrilaterals"}
    evidence = edge_evidence(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    candidates = np.asarray(candidates, np.float32)
    sizes = np.array([cv2.contourArea(quad) for quad in candidates])
    edge = np.sort(border_scores(candidates, evidence), axis=1)
    eligible = (sizes > 230) & (sizes < .15*np.prod(extent)) & (edge[:, 0] > .25) & (edge[:, 1] > .43)
    anchors = []
    for index in np.argsort(-edge.mean(axis=1)):
        if eligible[index] and not any(similar(candidates[index], other) for other in anchors):
            anchors.append(candidates[index])
    fitted = fit_plane(np.float32(anchors[:28]), extent)
    if fitted is None:
        return [], {"anchors": len(anchors), "fallback": "no consistent table plane"}
    plane, count = fitted
    gray = evidence[0]
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8)).apply(gray)
    edges = [cv2.Canny(gray, 22, 71), cv2.Canny(clahe, 34, 97)]
    proposals = [entry for mask in edges for entry in contour_quads(mask, plane)]
    proposals.extend(line_quads(gray, plane, extent))
    if not proposals:
        return [], {"anchors": count}
    metric, closed = zip(*proposals, strict=True)
    metric, closed = np.float32(metric), np.array(closed)
    widths, ratio, angles, _ = metrics(metric)
    good = (widths >= .68) & (widths <= 1.39) & (np.abs(ratio) < .18) & (np.abs(angles).max(axis=1) < .22)
    metric, closed, widths, ratio = metric[good], closed[good], widths[good], ratio[good]
    if not len(metric):
        return [], {"anchors": count}
    quads = project(metric.reshape(-1, 2), np.linalg.inv(plane)).reshape(-1, 4, 2)
    depth = plane_depth(quads, plane)
    good = np.isfinite(quads).all(axis=(1, 2)) & (quads.min(axis=1) >= 0).all(axis=1) & (
        quads.max(axis=1) <= np.array(shape) - 1).all(axis=1) & (
        (depth >= MIN_DEPTH) & (depth <= MAX_DEPTH)).all(axis=1)
    quads, closed, widths, ratio = quads[good], closed[good], widths[good], ratio[good]
    borders = np.sort(border_scores(quads, evidence), axis=1)
    score = (.54 * borders.mean(axis=1) + .27 * borders[:, 1] + .19 * borders[:, 2] +
             .055 * closed - .25 * np.abs(np.log(widths)) - .22 * np.abs(ratio))
    added, selected = [], []
    for index in np.argsort(-score):
        quad = reorder(quads[index])
        if score[index] < .36:
            break
        if borders[index, 2] < .51 or borders[index, 1] < .30 and not closed[index]:
            continue
        if any(similar(quad, other) for other in [*candidates, *selected]):
            continue
        if any(polygon_iou(quad, other) > .82 for other in candidates):
            continue
        added.append(from_quad(quad, extent, score=float(score[index]), branch="plane contour" if closed[index] else "plane edges"))
        selected.append(quad)
        if len(added) >= 18:
            break
    return added, {"anchors": count, "candidates": len(quads)}
