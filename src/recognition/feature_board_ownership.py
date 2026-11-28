"""Check whether a larger card already explains a smaller projected card."""

import cv2
import numpy as np

from feature_board_locator import CARD, SIZE


def bandpass(gray):
    smooth = cv2.GaussianBlur(np.float32(gray), (0, 0), 1.)
    return smooth, smooth - cv2.GaussianBlur(smooth, (0, 0), 2.5)


def local_correlation(first, second):
    def average(image):
        return cv2.boxFilter(image, -1, (19, 19))

    a, b = average(first), average(second)
    covariance = average(first * second) - a * b
    first_variance = np.maximum(0, average(first ** 2) - a ** 2)
    second_variance = np.maximum(0, average(second ** 2) - b ** 2)
    scale = np.sqrt(first_variance * second_variance)
    return covariance / np.maximum(scale, 1e-5), np.minimum(first_variance, second_variance)


class FeatureBoardOwnership:
    """Suppress a nested projection when the surrounding print explains its pixels."""

    def __init__(self, references):
        self.printings = {}
        seen = set()
        for reference in references:
            if reference.printing not in seen:
                self.printings.setdefault(reference.name, []).append(reference.gray)
                seen.add(reference.printing)

    def support_mask(self, proposal):
        query, edges = bandpass(cv2.cvtColor(np.asarray(proposal["image"]), cv2.COLOR_RGB2GRAY))
        best = np.zeros(query.shape, np.uint8)
        for gray in self.printings[proposal["name"]]:
            support = np.zeros(query.shape, np.uint8)
            sharp = np.float32(gray)
            variants = [sharp, *(cv2.GaussianBlur(sharp, (0, 0), sigma) for sigma in (1.8, 3.8, 5.2))]
            for variant in variants:
                first, second = bandpass(variant)
                brightness, variance = local_correlation(first, query)
                texture, detail = local_correlation(second, edges)
                support |= (brightness >= .75) & (texture >= .49) & (variance >= 10) & (detail >= 1.6)
            support[:7] = support[-7:] = 0
            support[:, :7] = support[:, -7:] = 0
            if support.sum() > best.sum():
                best = support
        return best

    @staticmethod
    def explained_fraction(candidate, owner, mask):
        owner_to_board = cv2.getPerspectiveTransform(CARD, owner["quad"])
        board_to_candidate = cv2.getPerspectiveTransform(candidate["quad"], CARD)
        pixels = cv2.warpPerspective(mask, board_to_candidate @ owner_to_board, SIZE, flags=cv2.INTER_NEAREST)
        return float(pixels.mean())

    def suppress(self, proposals):
        masks = {}
        kept = []
        by_area = sorted(((cv2.contourArea(item["quad"]), i) for i, item in enumerate(proposals)), reverse=True)
        for area, i in by_area:
            candidate = proposals[i]
            accounted_for = False
            for owner_area, j in kept:
                if owner_area < area * 1.30:
                    break
                owner = proposals[j]
                overlap, _ = cv2.intersectConvexConvex(candidate["quad"], owner["quad"])
                if overlap < area * .86:
                    continue
                if j not in masks:
                    masks[j] = self.support_mask(owner)
                explained = self.explained_fraction(candidate, owner, masks[j])
                if explained < .70:
                    continue
                if i not in masks:
                    masks[i] = self.support_mask(candidate)
                # A separate foreground card has stronger support from its own print.
                if explained >= masks[i][8:-8, 8:-8].mean() + .16:
                    accounted_for = True
                    break
            if not accounted_for:
                kept.append((area, i))
        return [proposals[i] for i in sorted(i for _, i in kept)]
