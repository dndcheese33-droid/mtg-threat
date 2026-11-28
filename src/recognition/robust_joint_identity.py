"""Offline crop reranking from spatially consistent clean-print parts."""

import cv2
import numpy as np
from PIL import Image

from art_match import POPCOUNT, descriptor


WIDTH, HEIGHT = 64, 90
SEARCH_X, SEARCH_Y = 6, 9
BORDER = 30
SCALES = (.78, .86, .94, 1, 1.07, 1.15, 1.24)
STANDARD_WEIGHT = .75
RECTIFIED_SIZE = (160, 224)
RECTIFIED_BLURS = (0., 1.5, 3., 5.)
CENTERED_WEIGHTS = (.55, .15, .30)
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
    if len(patches) < 4:
        return 0.
    maps = []
    for x, y, patch in patches:
        height, width = patch.shape
        search = query[y - SEARCH_Y:y + height + SEARCH_Y, x - SEARCH_X:x + width + SEARCH_X]
        maps.append(cv2.matchTemplate(search, patch, cv2.TM_CCOEFF_NORMED))
    # Combine parts at consistent offsets. The median frame can contain glare
    # or a neighboring card, so retain the four best-supported parts.
    best = np.partition(np.asarray(maps), -4, axis=0)[-4:]
    return float(best.mean(axis=0).max())


def centered_patches(gray):
    """Normalize patches on the same grid across rectified references."""
    gray = cv2.GaussianBlur(gray, (5, 5), 1.1)
    patches = np.asarray([gray[y:y + 45, x:x + 45].ravel()
                          for y in (15, 63, 111, 159) for x in (9, 57, 105)], dtype=np.float32)
    patches -= patches.mean(axis=1, keepdims=True)
    norms = np.linalg.norm(patches, axis=1, keepdims=True)
    return np.divide(patches, norms, out=np.zeros_like(patches), where=norms >= 45 * 5)


def centered_bank(image):
    gray = cv2.resize(np.asarray(image.convert("L")), RECTIFIED_SIZE, interpolation=cv2.INTER_AREA)
    return [centered_patches(cv2.GaussianBlur(gray, (0, 0), blur) if blur else gray) for blur in RECTIFIED_BLURS]


class PartIdentityIndex:
    """Reference-only index. Prediction accepts just a rectified crop."""

    def __init__(self, records, *, centered=False):
        names = []
        fingerprints = []
        banks = []
        centered_refs = []
        for _, name, _, _, path in records:
            with Image.open(path) as image:
                names.append(name)
                fingerprints.append(descriptor(image))
                banks.append(reference_patches(image))
                if centered:
                    centered_refs.append(centered_bank(image))
        if not names:
            raise ValueError("A non-empty clean-print reference gallery is required")
        self.names = names
        self.hashes = np.frombuffer(b"".join(fingerprints), dtype=np.uint8).reshape(-1, 52)
        self.banks = banks
        self.centered_refs = np.asarray(centered_refs) if centered else None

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
        """Standard similarity and part correlations for each clean printing."""
        views = (crop, crop.transpose(Image.Transpose.ROTATE_180))
        standard = self._standard(views)
        part_scores = np.zeros(len(self.names), dtype=np.float32)
        for image in views:
            gray = gray_thumbnail(image)
            padded = cv2.copyMakeBorder(gray, BORDER, BORDER, BORDER, BORDER, cv2.BORDER_REFLECT101)
            for index, bank in enumerate(self.banks):
                for patches in bank:
                    part_scores[index] = max(part_scores[index], patch_evidence(padded, patches))
        columns = [standard, part_scores]
        if self.centered_refs is not None:
            gray = cv2.resize(np.asarray(crop.convert("L")), RECTIFIED_SIZE, interpolation=cv2.INTER_AREA)
            query = np.asarray([centered_patches(image) for image in (gray, np.ascontiguousarray(gray[::-1, ::-1]))])
            correlations = np.einsum("rbpq,opq->orbp", self.centered_refs, query)
            best = np.partition(correlations, -6, axis=-1)[..., -6:].mean(axis=-1)
            columns.append(best.max(axis=(0, 2)))
        return np.column_stack(columns)

    def rank_names(self, crop, *, limit=5):
        weights = CENTERED_WEIGHTS if self.centered_refs is not None else (STANDARD_WEIGHT, 1 - STANDARD_WEIGHT)
        return self._rank(self.features(crop) @ weights, limit)

    def _rank(self, scores, limit):
        order = np.argsort(-scores, kind="stable")
        return tuple(dict.fromkeys(self.names[i] for i in order))[:limit]


def development_replay():
    """Replay the unchanged development boards with image-only naming."""
    from statistics import median
    from time import perf_counter

    from detect_cards import detect_cards
    from evaluate_boards import assigned, iou
    from joint_scanner_trial import DEV_SEED, IOU, PROFILES, render_trial_frame
    from train_board_detector import split_prints, visible_boxes

    records = split_prints()["dev"]
    index = PartIdentityIndex(records)
    result = {
        label: {"count": 0, "standard_top1": 0, "robust_top1": 0, "standard_top5": 0, "robust_top5": 0}
        for label in ("planted", "detector")
    }
    times = []

    def measure(crop, name, label):
        start = perf_counter()
        features = index.features(crop)
        times.append(1000 * (perf_counter() - start))
        standard = index._rank(features[:, 0], 5)
        robust = index._rank(features @ [STANDARD_WEIGHT, 1 - STANDARD_WEIGHT], 5)
        result[label]["count"] += 1
        result[label]["standard_top1"] += standard[:1] == (name,)
        result[label]["robust_top1"] += robust[:1] == (name,)
        result[label]["standard_top5"] += name in standard
        result[label]["robust_top5"] += name in robust

    for i in range(12):
        frame, cards, quads, square, rng = render_trial_frame(records, DEV_SEED + i, PROFILES[i % len(PROFILES)])
        truth = visible_boxes(quads, frame.size, with_indices=True)
        proposals = [proposal for proposal in detect_cards(frame) if proposal["detected"]]
        for card, _ in truth:
            quad = (quads[card] + rng.uniform(-2.5, 2.5, (4, 2))).astype(np.float32)
            transform = cv2.getPerspectiveTransform(quad, square)
            crop = Image.fromarray(cv2.warpPerspective(np.asarray(frame), transform, (160, 224)))
            measure(crop, cards[card][1], "planted")
        pairs = assigned(truth, proposals, lambda actual, proposal: iou(actual[1], proposal["bbox"]), IOU)
        for (card, _), proposal in pairs:
            measure(proposal["image"], cards[card][1], "detector")

    return {"development_split": result, "median_identity_ms": round(median(times), 3)}


if __name__ == "__main__":
    import json

    cv2.setNumThreads(1)
    print(json.dumps(development_replay(), indent=2))
