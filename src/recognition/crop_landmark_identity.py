"""Verify a rectified crop's shortlist using independent local landmarks."""

import cv2
import numpy as np

from feature_board_locator import CARD, SIZE, appearance_support, correspondences, extract
from robust_joint_identity import CENTERED_WEIGHTS


def aligned_support(reference, gray, source, target):
    limit = np.asarray(SIZE) * .14
    close = np.all(np.abs(source - target) <= limit, axis=1)
    if np.count_nonzero(close) < 5:
        return 0.
    source, target = source[close], target[close]
    affine, inliers = cv2.estimateAffinePartial2D(source, target, ransacReprojThreshold=3.,
                                                  maxIters=600, refineIters=10)
    if affine is None:
        return 0.
    reliable = inliers.ravel() != 0
    support = len(np.unique(target[reliable], axis=0))
    if support < 5 or cv2.contourArea(cv2.convexHull(source[reliable])) < 450:
        return 0.
    projected = cv2.transform(CARD[None], affine)[0]
    if np.any(np.abs(projected - CARD) > limit):
        return 0.
    correlation = appearance_support(gray, reference.gray, np.vstack((affine, (0., 0., 1.))))
    if correlation < .58:
        return 0.
    return correlation * min(1., support / 16)


class CropLandmarkIdentity:
    """Rank names from crop pixels and all clean references, with no board hint."""

    def __init__(self, index, locator):
        self.index = index
        self.references = locator.references
        self.sift = locator.sift
        self.matcher = locator.matcher
        self.names = index.names

    def values(self, crop, *, margin=.10):
        base = self.index.features(crop) @ CENTERED_WEIGHTS
        names = self.index._rank(base, 5)
        best = float(base.max())
        rival = max((score for name, score in zip(self.names, base, strict=True)
                     if name != names[0]), default=-np.inf)
        landmarks = np.zeros_like(base)
        if best - rival > margin:
            return base, landmarks

        gray = cv2.resize(np.asarray(crop.convert("L")), SIZE, interpolation=cv2.INTER_AREA)
        reversed_gray = np.ascontiguousarray(gray[::-1, ::-1])
        rotated_coordinates = np.asarray(SIZE, np.float32) - 1
        supported = {}
        for scale in (1, 2):
            points, features = extract(self.sift, gray, scale)
            for reference in self.references:
                if reference.name not in names:
                    continue
                pairs = correspondences(self.matcher, reference.descriptors, features)
                if len(pairs) < 5:
                    continue
                source = reference.points[pairs[:, 0]]
                target = points[pairs[:, 1]]
                score = max(aligned_support(reference, gray, source, target),
                            aligned_support(reference, reversed_gray, source, rotated_coordinates - target))
                supported[reference.name] = max(score, supported.get(reference.name, 0.))
        for i, name in enumerate(self.names):
            landmarks[i] = supported.get(name, 0.)
        return base, landmarks

    def rank_names(self, crop, *, limit=5):
        base, landmarks = self.values(crop)
        return self.index._rank(base + .35 * landmarks, limit)
