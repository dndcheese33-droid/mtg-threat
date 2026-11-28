"""Measure interior visual evidence for a projected reference card."""

from dataclasses import asdict, dataclass

import cv2
import numpy as np

from feature_board_locator import SIZE


ART_ROWS = (45, 73, 101)
X_TILES = (13, 48, 83, 118)
Y_TILES = (17, *ART_ROWS, 129, 157, 185)


@dataclass(frozen=True)
class InteriorEvidence:
    art_correlation: float
    art_edges: float
    art_tiles: int
    whole_edges: float
    supported_tiles: int
    support_span: float

    def as_dict(self):
        return asdict(self)

    def supports_projection(self):
        # Require two distinct artwork patches to agree in both luminance and
        # edges. With covered artwork, use agreement across the rest of the card.
        return ((self.art_edges >= .50 and self.art_tiles >= 2)
                or (self.whole_edges >= .75 and self.supported_tiles >= 8))


def normalized(values):
    centered = np.float32(values) - values.mean()
    return centered.ravel() / max(1., np.linalg.norm(centered))


def patch_profiles(image):
    smooth = cv2.GaussianBlur(np.float32(image), (0, 0), 1.15)
    edge = smooth - cv2.GaussianBlur(smooth, (0, 0), 2.65)
    return [(x, y, smooth[y:y + 26, x:x + 27], edge[y:y + 26, x:x + 27])
            for y in Y_TILES for x in X_TILES]


def evidence(artwork, observation):
    art = []
    all_edges = []
    locations = []
    for (x, y, reference_gray, reference_edges), (_, _, seen_gray, seen_edges) in zip(
            artwork, observation, strict=True):
        if min(reference_gray.std(), seen_gray.std()) < 6:
            continue
        similarity = float(normalized(reference_gray) @ normalized(seen_gray))
        texture = float(normalized(reference_edges) @ normalized(seen_edges))
        all_edges.append(texture)
        support = similarity >= .57 and texture >= .27
        if support:
            locations.append((x, y))
        if y in ART_ROWS:
            art.append((similarity, texture, support))
    gray = sorted((row[0] for row in art), reverse=True)
    edges = sorted((row[1] for row in art), reverse=True)
    span = max((np.hypot(a - c, b - d) for a, b in locations for c, d in locations), default=0.)
    return InteriorEvidence(
        sum(gray[:2]) / 2,
        sum(edges[:2]) / 2,
        sum(row[2] for row in art),
        sum(sorted(all_edges, reverse=True)[:5]) / 5,
        len(locations),
        float(span / np.hypot(*SIZE)),
    )


class FeatureBoardEvidence:
    """Verify artwork inside a quad, where shared frame borders contribute less."""

    def __init__(self, references):
        self.artwork = {}
        for ref in references:
            if ref.printing in self.artwork:
                continue
            image = ref.gray
            blur = [image, *(cv2.GaussianBlur(image, (0, 0), sigma) for sigma in (2.4, 4.5))]
            self.artwork[ref.printing] = [patch_profiles(appearance) for appearance in blur]

    def measure(self, prediction):
        gray = cv2.cvtColor(np.asarray(prediction["image"]), cv2.COLOR_RGB2GRAY)
        query = patch_profiles(gray)
        measurements = [evidence(artwork, query) for artwork in self.artwork[prediction["printing"]]]
        return max(measurements, key=lambda score: score.whole_edges + .24 * score.art_edges)

    def accepts(self, prediction):
        return self.measure(prediction).supports_projection()
