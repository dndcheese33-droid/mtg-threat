"""Offline crop reranking from spatially consistent clean-print parts."""

import cv2
import numpy as np
from PIL import Image

from art_match import POPCOUNT, descriptor


WIDTH, HEIGHT = 64, 90
SEARCH_X, SEARCH_Y = 6, 9
BORDER = 30
SCALES = (.78, .86, .94, 1, 1.07, 1.15, 1.24)
REGIONS = (
    (.10, .055, .70, .15),
    (.12, .14, .44, .36), (.39, .14, .70, .36), (.65, .14, .89, .36),
    (.12, .31, .44, .54), (.39, .31, .70, .54), (.65, .31, .89, .54),
    (.10, .55, .43, .76), (.42, .55, .87, .76), (.12, .73, .85, .91),
)


def gray_thumbnail(image):
    gray = np.asarray(image.convert("L"))
    return cv2.resize(gray, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)


def reference_patches(image):
    gray = gray_thumbnail(image)
    scales = []
    for scale in SCALES:
        width, height = round(WIDTH * scale), round(HEIGHT * scale)
        resized = cv2.resize(gray, (width, height), interpolation=cv2.INTER_LINEAR)
        shift_x = BORDER + (WIDTH - width) // 2
        shift_y = BORDER + (HEIGHT - height) // 2
        patches = []
        for x0, y0, x1, y1 in REGIONS:
            left, right = round(x0 * width), round(x1 * width)
            top, bottom = round(y0 * height), round(y1 * height)
            pixels = resized[top:bottom, left:right].copy()
            if pixels.std() > 3:
                patches.append((left + shift_x, top + shift_y, pixels))
        scales.append(patches)
    return scales


def patch_evidence(query, patches):
    """Compare patches at shared offsets, tolerating missing or occluded parts."""
    maps = []
    for x, y, patch in patches:
        height, width = patch.shape
        search = query[y - SEARCH_Y:y + height + SEARCH_Y, x - SEARCH_X:x + width + SEARCH_X]
        maps.append(cv2.matchTemplate(search, patch, cv2.TM_CCOEFF_NORMED))
    if len(maps) < 4:
        return np.zeros(4, dtype=np.float32)
    # A consistent offset across multiple parts provides stronger evidence
    # than independent maxima. Keep both so a reranker can handle occlusion.
    evidence = np.asarray(maps)
    sorted_maps = np.sort(evidence, axis=0)
    independent = np.sort(evidence.max(axis=(1, 2)))[-6:].mean()
    return np.asarray([
        sorted_maps[-4:].mean(axis=0).max(),
        independent,
        sorted_maps[-5:].mean(axis=0).max(),
        sorted_maps[-7:].mean(axis=0).max(),
    ])


class PartIdentityIndex:
    """Reference-only index. Prediction accepts just a rectified crop."""

    def __init__(self, records):
        names = []
        fingerprints = []
        banks = []
        for _, name, _, _, path in records:
            with Image.open(path) as image:
                names.append(name)
                fingerprints.append(descriptor(image))
                banks.append(reference_patches(image))
        if not names:
            raise ValueError("A non-empty clean-print reference gallery is required")
        self.names = names
        self.hashes = np.frombuffer(b"".join(fingerprints), dtype=np.uint8).reshape(-1, 52)
        self.banks = banks

    def _standard(self, views):
        results = []
        for image in views:
            vector = np.frombuffer(descriptor(image), dtype=np.uint8)
            different = POPCOUNT[self.hashes[:, :40] ^ vector[:40]]
            histogram_delta = np.abs(self.hashes[:, 40:].astype(np.int16) - vector[40:]).sum(axis=1)
            results.append(1 - .62 * different[:, :32].sum(axis=1) / 256
                           - .23 * different[:, 32:].sum(axis=1) / 64
                           - .15 * histogram_delta / 1530)
        return np.maximum.reduce(results)

    def features(self, crop):
        views = (crop, crop.transpose(Image.Transpose.ROTATE_180))
        standard = self._standard(views)
        part_scores = np.zeros((len(self.names), 4), dtype=np.float32)
        for image in views:
            gray = gray_thumbnail(image)
            padded = cv2.copyMakeBorder(gray, BORDER, BORDER, BORDER, BORDER, cv2.BORDER_REFLECT101)
            for index, bank in enumerate(self.banks):
                for patches in bank:
                    part_scores[index] = np.maximum(part_scores[index], patch_evidence(padded, patches))
        return np.column_stack((standard, part_scores))

    def rank_names(self, crop, *, model=None, limit=5):
        rows = self.features(crop)
        scores = rows[:, 1] if model is None else model.decision_function(rows)
        order = np.argsort(-scores, kind="stable")
        return tuple(dict.fromkeys(self.names[i] for i in order))[:limit]
