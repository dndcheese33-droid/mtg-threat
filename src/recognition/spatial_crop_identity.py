"""Clean-reference crop verification from aligned artwork and text patches."""

import cv2
import numpy as np
from PIL import Image

from robust_joint_identity import CENTERED_WEIGHTS, PartIdentityIndex


WIDTH, HEIGHT = 88, 124
PADDING = 16
SHIFT = 7
RANK_MARGIN = .10
SHORTLIST_NAMES = 5
SCALES = ((.84, .89), (.89, .92), (.93, .96), (.97, .98), (1., 1.), (1.06, 1.06), (1.13, 1.13))
LOCAL_DRIFT = np.ones((3, 3), dtype=np.uint8)
REGIONS = (
    (.11, .056, .63, .139), (.30, .062, .81, .145),
    (.10, .148, .42, .315), (.34, .148, .66, .315), (.58, .148, .90, .315),
    (.10, .276, .42, .450), (.34, .276, .66, .450), (.58, .276, .90, .450),
    (.10, .398, .42, .548), (.34, .398, .66, .548), (.58, .398, .90, .548),
    (.09, .523, .73, .615), (.11, .589, .53, .744), (.46, .589, .88, .744),
    (.11, .720, .53, .882), (.46, .720, .88, .882),
)


def thumbnail(image):
    pixels = np.asarray(image.convert("L"))
    return cv2.resize(pixels, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)


def bandpass(gray):
    smooth = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), .78)
    return smooth - cv2.GaussianBlur(smooth, (0, 0), 2.8)


def patch_bank(gray):
    for sx, sy in SCALES:
        width, height = round(WIDTH * sx), round(HEIGHT * sy)
        scaled = cv2.resize(gray, (width, height), interpolation=cv2.INTER_LINEAR)
        band = bandpass(scaled)
        x_offset = PADDING + (WIDTH - width) // 2
        y_offset = PADDING + (HEIGHT - height) // 2
        patches = []
        for x0, y0, x1, y1 in REGIONS:
            x, y = round(x0 * width), round(y0 * height)
            xs = slice(x, round(x1 * width))
            ys = slice(y, round(y1 * height))
            detail = band[ys, xs].copy()
            if detail.std() >= 1.4:
                patches.append((x + x_offset, y + y_offset, detail))
        yield patches


def spatial_support(query, patches):
    """Require multiple patches to agree on a global crop translation."""
    if len(patches) < 6:
        return 0.
    maps = []
    for left, top, patch in patches:
        height, width = patch.shape
        x = slice(left - SHIFT, left + width + SHIFT)
        y = slice(top - SHIFT, top + height + SHIFT)
        agreement = cv2.matchTemplate(query[y, x], patch, cv2.TM_CCOEFF_NORMED)
        # Slight perspective skew can move individual patches by a pixel.
        relaxed = cv2.dilate(agreement, LOCAL_DRIFT)
        maps.append(cv2.addWeighted(relaxed, .65, agreement, .35, 0.))
    best = np.partition(np.asarray(maps), -6, axis=0)[-6:]
    return float(best.mean(axis=0).max())


class SpatialCropIdentity:
    """Rank names using a clean gallery, without locator hypotheses."""

    def __init__(self, records):
        records = list(records)
        self.baseline = PartIdentityIndex(records, centered=True)
        self.names = np.asarray(self.baseline.names)
        self.banks = []
        for *_, path in records:
            with Image.open(path) as image:
                self.banks.append(list(patch_bank(thumbnail(image))))

    def spatial_features(self, crop, *, candidates=None):
        if candidates is None:
            candidates = range(len(self.banks))
        features = np.zeros(len(candidates), dtype=np.float32)
        gray = thumbnail(crop)
        for view in (gray, np.ascontiguousarray(gray[::-1, ::-1])):
            padded = cv2.copyMakeBorder(view, PADDING, PADDING, PADDING, PADDING, cv2.BORDER_REFLECT101)
            band = bandpass(padded)
            for j, candidate in enumerate(candidates):
                support = max(spatial_support(band, patches) for patches in self.banks[candidate])
                features[j] = max(features[j], support)
        return features

    def rank_names(self, crop, *, limit=5):
        baseline = self.baseline.features(crop) @ CENTERED_WEIGHTS
        ranked = self.baseline._rank(baseline, len(self.names))
        rival = baseline[self.names != ranked[0]].max(initial=-np.inf)
        if baseline.max() - rival > RANK_MARGIN:
            return ranked[:limit]

        candidates = np.flatnonzero(np.isin(self.names, ranked[:SHORTLIST_NAMES]))
        spatial = self.spatial_features(crop, candidates=candidates)
        scores = .35 * baseline[candidates] + .65 * spatial
        order = np.argsort(-scores, kind="stable")
        names = tuple(dict.fromkeys(self.names[candidates[order]]))
        return (names + ranked[SHORTLIST_NAMES:])[:limit]
