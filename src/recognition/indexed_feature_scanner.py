"""Offline card scanner with a shared landmark index and repeated-instance fits."""

from collections import defaultdict
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

from art_match import POPCOUNT, descriptor
from crop_landmark_identity import CropLandmarkIdentity
from feature_board_evidence import FeatureBoardEvidence
from feature_board_locator import CARD, SIZE, FeatureBoardLocator, ReferenceFeatures, duplicate, extract, verify_model
from feature_board_ownership import FeatureBoardOwnership
from robust_joint_identity import PartIdentityIndex


def matrix_matches(reference, query):
    """Use one distance matrix for both directions of the ratio test."""
    if min(len(reference), len(query)) < 2:
        return np.empty((0, 2), np.int32)
    similarities = reference @ query.T
    similarities *= 2
    similarities -= np.einsum("ij,ij->i", reference, reference)[:, None]
    similarities -= np.einsum("ij,ij->i", query, query)[None, :]
    source, target = np.arange(len(reference)), np.arange(len(query))
    best_target = similarities.argmax(axis=1)
    best_source = similarities.argmax(axis=0)
    forward = similarities[source, best_target]
    reverse = similarities[best_source, target]
    similarities[source, best_target] = -np.inf
    next_target = similarities.max(axis=1)
    similarities[source, best_target] = forward
    similarities[best_source, target] = -np.inf
    next_source = similarities.max(axis=0)
    first = np.maximum(-forward, 0) / np.maximum(-next_target, 1e-14)
    second = np.maximum(-reverse, 0) / np.maximum(-next_source, 1e-14)
    limit = .87 ** 2
    pairs = {(i, best_target[i]): first[i] for i in np.flatnonzero(first < limit)}
    for j in np.flatnonzero(second < limit):
        pair = best_source[j], j
        pairs[pair] = min(pairs.get(pair, 1.), second[j])
    return np.asarray(sorted(pairs, key=pairs.get), dtype=np.int32).reshape(-1, 2)


class LandmarkGallery:
    """Retrieve likely printings by grouping local matches before exact verification."""

    def __init__(self, records):
        self.records = tuple(records)
        self.lookup = FeatureBoardLocator(self.records, variants=(0., 1.7, 3.2))
        self.references = defaultdict(list)
        self.variants = lru_cache(maxsize=48)(self._variants)
        self.evidence = lru_cache(maxsize=48)(self._evidence)
        positions = {row[0]: i for i, row in enumerate(self.records)}
        descriptors, print_indices = [], []
        for variant in self.lookup.references:
            self.references[variant.printing].append(variant)
            count = min(160, len(variant.descriptors))
            sample = np.linspace(0, len(variant.descriptors) - 1, count, dtype=np.int32)
            descriptors.append(variant.descriptors[sample])
            print_indices.extend([positions[variant.printing]] * count)
        if not descriptors:
            raise ValueError("The gallery has no usable landmark descriptors")
        self.data = np.vstack(descriptors)
        self.print_indices = np.asarray(print_indices, dtype=np.int32)
        self.index = cv2.flann_Index(self.data, {"algorithm": 1, "trees": 4})

    def _variants(self, printing):
        known = self.references[printing]
        if not known:
            return ()
        sharp = known[0]
        gray = cv2.GaussianBlur(sharp.gray, (0, 0), 5.5)
        points, features = extract(self.lookup.sift, gray)
        if len(points) < 5:
            return known
        return (*known, ReferenceFeatures(printing, sharp.name, gray, points, features))

    def _evidence(self, printing):
        return FeatureBoardEvidence(self.references[printing][:1])

    def votes(self, keypoints, features, size):
        result = np.zeros(len(self.records), dtype=np.float32)
        if not len(features):
            return result
        indices, distances = self.index.knnSearch(features, min(8, len(self.data)), params={"checks": 64})
        owners = self.print_indices[indices]
        weight = np.maximum(0., 1 - distances / .43) ** 2
        np.putmask(weight, distances > distances[:, :1] + .11, 0.)
        # Don't reward one location repeatedly for matching blur variants of a print.
        for j in range(1, owners.shape[1]):
            weight[np.any(owners[:, j:j + 1] == owners[:, :j], axis=1), j] = 0
        weights = weight.ravel()
        global_votes = np.bincount(owners.ravel(), weights, minlength=len(result))
        grid = (4, 3)
        for shift in (0., .5):
            x, y = np.clip(np.int32(keypoints / size * grid + shift), 0, np.asarray(grid) - 1).T
            group = (y * grid[0] + x)[:, None] * len(result) + owners
            local = np.bincount(group.ravel(), weights, minlength=12 * len(result)).reshape(12, -1)
            np.maximum(result, local.max(axis=0), out=result)
        return result + .14 * global_votes


def fit_projection(gray, reference, source, target):
    """Evaluate projective and simpler transforms against the captured pixels."""
    model, mask = cv2.findHomography(source, target, cv2.USAC_MAGSAC, 3., maxIters=1000)
    projection = verify_model(gray, reference, source, target, model, mask, .54)
    candidates = [projection] if projection is not None else []
    if projection is not None and projection["appearance"] >= .8 and projection["support"] >= 8:
        return candidates
    for solver in (cv2.estimateAffine2D, cv2.estimateAffinePartial2D):
        model, mask = solver(source, target, ransacReprojThreshold=3., maxIters=800)
        projection = verify_model(gray, reference, source, target, model, mask, .58)
        if projection is not None:
            candidates.append(projection)
    return candidates


def unexplained_points(points, projections):
    unexplained = np.ones(len(points), dtype=bool)
    for item in projections:
        quad = item["quad"]
        center = quad.mean(axis=0)
        inner = center + .90 * (quad - center)
        edges = np.roll(inner, -1, axis=0) - inner
        delta = points[:, None, :] - inner
        inside = (edges[:, 0] * delta[:, :, 1] >= edges[:, 1] * delta[:, :, 0]).all(axis=1)
        unexplained &= ~inside
    return unexplained


class IndexedBoardLocator:
    """Fit more than one physical card when the same printing appears repeatedly."""

    def __init__(self, gallery, *, shortlist=24, max_instances=4):
        self.gallery = gallery
        self.shortlist = shortlist
        self.max_instances = max_instances
        self.ownership = FeatureBoardOwnership(gallery.lookup.references)

    def proposals(self, gray, views, indices):
        candidates = []
        for i in indices:
            printing = self.gallery.records[i][0]
            for reference in self.gallery.variants(printing):
                for points, data in views:
                    matches = matrix_matches(reference.descriptors, data)
                    source, target = reference.points[matches[:, 0]], points[matches[:, 1]]
                    for _ in range(self.max_instances):
                        if len(source) < 5:
                            break
                        fits = fit_projection(gray, reference, source, target)
                        if not fits:
                            break
                        candidates.extend(fits)
                        best = max(fits, key=lambda item: item["score"])
                        if best["support"] < 6:
                            break
                        transform = cv2.getPerspectiveTransform(CARD, best["quad"])
                        predicted = cv2.perspectiveTransform(source[None], transform)[0]
                        remaining = np.linalg.norm(predicted - target, axis=1) >= 3.8
                        if remaining.all():
                            break
                        source, target = source[remaining], target[remaining]
        return candidates

    def confirm(self, rgb, candidates, found):
        for item in sorted(candidates, key=lambda entry: entry["score"], reverse=True):
            if any(duplicate(item["quad"], other["quad"], item["name"] == other["name"]) for other in found):
                continue
            warp = cv2.getPerspectiveTransform(item["quad"], CARD)
            item["image"] = Image.fromarray(cv2.warpPerspective(rgb, warp, SIZE))
            if self.gallery.evidence(item["printing"]).accepts(item):
                found.append(item)
        return self.ownership.suppress(found)

    def locate(self, board):
        rgb = np.asarray(board)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        scales = (1, 2, 3) if min(gray.shape) <= 275 else (1, 2)
        views = [extract(self.gallery.lookup.sift, gray, scale) for scale in scales]
        count = len(self.gallery.records)
        if self.shortlist is None or count <= self.shortlist:
            return self.confirm(rgb, self.proposals(gray, views, range(count)), [])

        votes = np.maximum.reduce([self.gallery.votes(points, data, board.size) for points, data in views])
        leading = np.argsort(-votes, kind="stable")[:self.shortlist]
        found = self.confirm(rgb, self.proposals(gray, views, leading), [])
        if not found:
            return found
        # A large, readable card can dominate the initial shortlist. Reuse
        # unexplained landmarks to nominate printings in the quieter regions.
        remainder = []
        for points, data in views:
            keep = unexplained_points(points, found)
            remainder.append((points[keep], data[keep]))
        votes = np.maximum.reduce([self.gallery.votes(points, data, board.size) for points, data in remainder])
        votes[leading] = 0
        rescue = np.argsort(-votes, kind="stable")[:8]
        rescue = rescue[votes[rescue] >= 1.]
        return self.confirm(rgb, self.proposals(gray, remainder, rescue), found)


class IndexedCropIdentity:
    """Shortlist across the full gallery, then rank parts and local landmarks."""

    def __init__(self, gallery):
        self.gallery = gallery
        self.part_ranker = lru_cache(maxsize=8)(self._part_ranker)
        hashes = []
        for *_, path in gallery.records:
            with Image.open(path) as image:
                hashes.append(descriptor(image))
        self.hashes = np.frombuffer(b"".join(hashes), np.uint8).reshape(-1, 52)
        self.histograms = self.hashes[:, 40:].astype(np.int16)

    def compact_scores(self, crop):
        scores = []
        for image in (crop, crop.transpose(Image.Transpose.ROTATE_180)):
            vector = np.frombuffer(descriptor(image), np.uint8)
            bits = POPCOUNT[self.hashes[:, :40] ^ vector[:40]]
            color = np.abs(self.histograms - vector[40:]).sum(axis=1) / 1530
            scores.append(1 - .62 * bits[:, :32].sum(axis=1) / 256 - .23 * bits[:, 32:].sum(axis=1) / 64 - .15 * color)
        return np.maximum.reduce(scores)

    def _part_ranker(self, selection):
        records = [self.gallery.records[i] for i in selection]
        parts = PartIdentityIndex(records, centered=True)
        locator = self.gallery.lookup
        # Crop landmark matching gets the same reference bank, never the board's
        # chosen printing or any other board-derived information.
        ranker = CropLandmarkIdentity(parts, locator)
        ranker.references = [variant for row in records for variant in self.gallery.variants(row[0])]
        return ranker

    def rank_names(self, crop, *, limit=5):
        if len(self.gallery.records) <= 18:
            return self.part_ranker(tuple(range(len(self.gallery.records)))).rank_names(crop, limit=limit)
        compact = self.compact_scores(crop)
        gray = cv2.resize(np.asarray(crop.convert("L")), SIZE, interpolation=cv2.INTER_AREA)
        points, features = extract(self.gallery.lookup.sift, gray)
        votes = self.gallery.votes(points, features, SIZE)
        indices = np.r_[np.argsort(-compact, kind="stable")[:10], np.argsort(-votes, kind="stable")[:8]]
        shortlist = tuple(sorted(set(indices)))
        return self.part_ranker(shortlist).rank_names(crop, limit=limit)
