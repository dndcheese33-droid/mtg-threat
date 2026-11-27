"""Recognize a card image by nearest perceptual hash, then print its threat score."""

import argparse
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image

from build_card_db import image_hashes
from art_match import image_matches


HASH_DB = Path(__file__).with_name("card_hashes.json")
CATALOG = Path(__file__).resolve().parents[2] / "data" / "card_catalog.json"


def identify(image_path, database_path=HASH_DB, max_distance=20, candidate_names=None, database_entries=None, query_hashes=None):
    with Image.open(image_path) as image:
        image.load()
        return identify_image(
            image, database_path=database_path, max_distance=max_distance,
            candidate_names=candidate_names, database_entries=database_entries,
            query_hashes=query_hashes,
        )


@lru_cache(maxsize=2)
def _catalog_names(modified):
    return tuple(card["name"] for card in json.loads(CATALOG.read_text(encoding="utf-8")))


def identify_image(image, database_path=HASH_DB, max_distance=20, candidate_names=None, database_entries=None, query_hashes=None, prewarped=False, exclude_prints=(), allow_abstention=False):
    """Identify an already-open PIL image without writing an uploaded file."""
    if database_entries is None:
        with Path(database_path).open("r", encoding="utf-8") as source:
            entries = json.load(source)
    else:
        entries = database_entries
    names = sorted(set(candidate_names)) if candidate_names is not None else sorted({entry["name"] for entry in entries})
    if candidate_names is None and CATALOG.exists():
        try:
            names = _catalog_names(CATALOG.stat().st_mtime_ns)
        except (OSError, ValueError, KeyError, TypeError):
            pass

    views = _card_views(image) if not prewarped else []
    if database_entries is None or exclude_prints:
        primary = rank_image(image, views, candidate_names, exclude_prints, title_names=names)
        if primary:
            if not primary["name"] and not allow_abstention:
                raise LookupError("Image and title evidence did not reach the confidence threshold.")
            return primary
    if query_hashes is None:
        query_hashes = [image_hashes(view) for view in views]
    # The unwarped image is often the cleanest title crop in downloaded print scans;
    # also inspect the best perspective correction for angled photos.
    ocr_names = [_read_title(image)]
    if not prewarped and views and views[0].size != image.size:
        ocr_names.append(_read_title(views[0]))
    ocr_best = max(ocr_names, key=lambda value: value[1], default=("", 0.0))
    normalized = _normalize(ocr_best[0])
    fuzzy = _fuzzy_matches(normalized, names)
    fuzzy_best = fuzzy[0] if fuzzy else (0.0, "")

    art_distances = {}
    full_distances = {}
    tiny_image = max(image.size) <= 105
    allowed_names = set(names)
    for entry in entries:
        if entry["name"] not in allowed_names:
            continue
        best_distance = 128
        for query in query_hashes:
            full_distance = (int(query["hash"], 16) ^ int(entry["hash"], 16)).bit_count()
            if tiny_image:
                name = entry["name"]
                full_distances[name] = min(full_distances.get(name, 64), full_distance)
            title_distance = (int(query["title_hash"], 16) ^ int(entry["title_hash"], 16)).bit_count()
            best_distance = min(best_distance, full_distance + title_distance)
        art_distances[entry["name"]] = min(art_distances.get(entry["name"], 128), best_distance)

    candidates = set(name for _, name in fuzzy[:5])
    candidates.update(sorted(art_distances, key=art_distances.get)[:5])
    if fuzzy_best[1]:
        candidates.add(fuzzy_best[1])
    ranked = []
    for name in candidates:
        similarity = next((score for score, candidate in fuzzy if candidate == name), 0.0)
        distance = art_distances.get(name, 128)
        # OCR establishes the title; known-printing art hashes break close OCR ties.
        combined = similarity * 100 - distance * 0.15 if normalized else 128 - distance
        ranked.append((combined, name, similarity, distance))
    ranked.sort(key=lambda row: (-row[0], row[1].casefold()))
    if not ranked or (fuzzy_best[0] < 0.45 and ranked[0][3] > max_distance * 2):
        # For tiny crops the title hash degrades faster than the full print hash.
        # Only rescue an abstention when the print match is close and unambiguous.
        nearest = sorted(full_distances.items(), key=lambda row: (row[1], row[0]))[:2]
        if len(nearest) == 2 and nearest[0][1] <= min(8, max_distance) and nearest[1][1] - nearest[0][1] >= 5:
            name, distance = nearest[0]
            return {
                "name": name, "hash_distance": distance, "title_similarity": 0.0,
                "candidates": [{"name": name, "title_similarity": 0.0, "art_hash_distance": distance}],
            }
        raise LookupError(
            f"No confident match (closest hash distance: {ranked[0][3] if ranked else 'none'})."
        )
    return {
        "name": ranked[0][1],
        "hash_distance": ranked[0][3],
        "title_similarity": round(ranked[0][2], 4),
        "candidates": [
            {"name": name, "title_similarity": round(similarity, 4), "art_hash_distance": distance}
            for _, name, similarity, distance in ranked[:5]
        ],
    }


def rank_image(image, corrected_views=(), names=None, exclude_prints=(), seed_only=False, title_names=None):
    """Rank candidates even when the best candidate must be left unconfirmed."""
    views = [image, *corrected_views[:1]]
    if image.width > image.height:
        views.extend(image.transpose(turn) for turn in (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270))
    else:
        views.append(image.transpose(Image.Transpose.ROTATE_180))
    matches = image_matches(views, names, exclude_prints, seed_only)
    if not seed_only and not exclude_prints and (not matches or matches[0][1] < .87):
        lands = image_matches(views, names, exclude_prints, seed_only, full_bleed=True)
        if lands:
            name, score = lands[0]
            reliable = score >= (.81 if any(candidate == name for candidate, _ in matches[:5]) else .88)
            lead = score - (lands[1][1] if len(lands) > 1 else 0)
            adjusted = min(.91, score - .012)
            if reliable and lead >= .045 and (not matches or adjusted > matches[0][1]):
                matches = [(name, adjusted), *((key, value) for key, value in matches if key != name)][:15]
    if not seed_only and not exclude_prints and (
        not matches or matches[0][1] < .80 or len(matches) > 1 and matches[0][1] - matches[1][1] < .025
    ):
        merged = dict(matches)
        for name, score in image_matches(views, names, exclude_prints, seed_only, expanded=True):
            merged[name] = max(score, merged.get(name, 0))
        matches = sorted(merged.items(), key=lambda item: (-item[1], item[0]))[:15]
    if not matches:
        return None
    title, reliability = _read_title(image)
    title_matches = dict((name, score) for score, name in _fuzzy_matches(
        _normalize(title), title_names or names or [name for name, _ in matches]))
    scores = dict(matches)
    if reliability >= .72:
        for name, score in title_matches.items():
            if score >= .82:
                scores.setdefault(name, .60)
    ranked = sorted(
        ((.74 * score + .26 * title_matches.get(name, 0) if reliability >= .72 and title_matches.get(name, 0) >= .65 else score,
          name, score, title_matches.get(name, 0)) for name, score in scores.items()),
        key=lambda row: (-row[0], row[1]),
    )
    best, name, art, title_score = ranked[0]
    lead = best - (ranked[1][0] if len(ranked) > 1 else 0)
    accept = (art >= .80 and lead >= .025) or (title_score >= .92 and reliability >= .72 and lead >= .012)
    return {
        "name": name if accept else "", "hash_distance": None, "title_similarity": title_score,
        "candidates": [{"name": key, "confidence": round(score, 4), "art_similarity": round(art_score, 4),
                        "title_similarity": round(text, 4)} for score, key, art_score, text in ranked[:5]],
    }


def _normalize(text):
    return re.sub(r"[^a-z0-9]", "", text.casefold())


@lru_cache(maxsize=1)
def _rapid_ocr():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def _read_title(image):
    """Read the title strip with local CPU RapidOCR."""
    try:
        import numpy as np
        engine = _rapid_ocr()
    except ImportError:
        return "", 0.0
    strip = image.convert("RGB").crop((0, 0, image.width, max(1, int(image.height * 0.18))))
    pixels = strip.tobytes()
    key = hashlib.sha256(pixels).hexdigest()
    return _read_title_cached(key, pixels, strip.width, strip.height)


@lru_cache(maxsize=512)
def _read_title_cached(key, pixels, width, height):
    import numpy as np

    engine = _rapid_ocr()
    strip = np.frombuffer(pixels, dtype=np.uint8).reshape((height, width, 3))
    try:
        result, _ = engine(strip, use_det=True, use_cls=False, use_rec=True)
    except (OSError, RuntimeError, ValueError):
        return "", 0.0
    if not result:
        return "", 0.0
    result = sorted(result, key=lambda row: row[0][0][0])
    return " ".join(str(row[1]) for row in result), max(float(row[2]) for row in result)


@lru_cache(maxsize=8)
def _normalized_names(names):
    return {_normalize(name): name for name in names}


def _fuzzy_matches(normalized, names):
    if not normalized:
        return []
    try:
        from rapidfuzz import fuzz, process

        by_normalized = _normalized_names(tuple(names))
        matches = process.extract(normalized, by_normalized.keys(), scorer=fuzz.ratio, limit=10)
        return sorted(((score / 100.0, by_normalized[choice]) for choice, score, _ in matches), reverse=True)
    except ImportError:
        import difflib

        return sorted(
            ((difflib.SequenceMatcher(None, normalized, _normalize(name)).ratio(), name) for name in names),
            reverse=True,
        )[:10]


def _card_views(image):
    """Correct perspective when OpenCV is available and try all four rotations."""
    views = []
    try:
        import cv2
        import numpy as np

        rgb = np.asarray(image.convert("RGB"))
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 120)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        height, width = gray.shape
        for contour in sorted(contours, key=cv2.contourArea, reverse=True):
            perimeter = cv2.arcLength(contour, True)
            polygon = cv2.approxPolyDP(contour, 0.02 * perimeter, True)
            if len(polygon) != 4 or cv2.contourArea(contour) < width * height * 0.12:
                continue
            points = polygon.reshape(4, 2).astype("float32")
            sums, diffs = points.sum(axis=1), np.diff(points, axis=1).reshape(4)
            ordered = np.array([points[np.argmin(sums)], points[np.argmin(diffs)], points[np.argmax(sums)], points[np.argmax(diffs)]], dtype="float32")
            target = np.array([[0, 0], [599, 0], [599, 839], [0, 839]], dtype="float32")
            warped = cv2.warpPerspective(rgb, cv2.getPerspectiveTransform(ordered, target), (600, 840))
            views.append(Image.fromarray(warped))
            break
    except ImportError:
        pass
    if not views:
        views.append(image.convert("RGB"))
    originals = list(views)
    for view in originals:
        for angle in (90, 180, 270):
            views.append(view.rotate(angle, expand=True))
    return views


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Path to a card photo or image")
    args = parser.parse_args()
    match = identify(args.image)

    # Import from the sibling source tree when invoked as a script.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scoring"))
    from scorer import score_card

    result = score_card(match["name"])
    print(f"Card: {match['name']}")
    print(f"Threat score: {result['score']}/10")
    print(f"Reason: {result['reason']}")
    print(f"Hash distance: {match['hash_distance']}/64")


if __name__ == "__main__":
    main()
