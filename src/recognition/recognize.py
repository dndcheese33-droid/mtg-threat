"""Recognize a card image by nearest perceptual hash, then print its threat score."""

import argparse
import difflib
import json
import re
from pathlib import Path

from PIL import Image

from build_card_db import image_hashes


HASH_DB = Path(__file__).with_name("card_hashes.json")
CATALOG = Path(__file__).resolve().parents[2] / "data" / "card_catalog.json"


def identify(image_path, database_path=HASH_DB, max_distance=20, candidate_names=None):
    with Image.open(image_path) as image:
        image.load()
        return identify_image(
            image, database_path=database_path, max_distance=max_distance,
            candidate_names=candidate_names,
        )


def identify_image(image, database_path=HASH_DB, max_distance=20, candidate_names=None):
    """Identify an already-open PIL image without writing an uploaded file."""
    with Path(database_path).open("r", encoding="utf-8") as source:
        entries = json.load(source)
    names = sorted(set(candidate_names)) if candidate_names is not None else sorted({entry["name"] for entry in entries})
    if candidate_names is None and CATALOG.exists():
        try:
            names = [card["name"] for card in json.loads(CATALOG.read_text(encoding="utf-8"))]
        except (OSError, ValueError, KeyError, TypeError):
            pass

    views = _card_views(image)
    ocr_names = [_read_title(view) for view in views]
    ocr_best = max(ocr_names, key=lambda value: value[1], default=("", 0.0))
    normalized = _normalize(ocr_best[0])
    fuzzy = sorted(
        ((difflib.SequenceMatcher(None, normalized, _normalize(name)).ratio(), name) for name in names),
        reverse=True,
    ) if normalized else []
    fuzzy_best = fuzzy[0] if fuzzy else (0.0, "")

    art_distances = {}
    allowed_names = set(names)
    for entry in entries:
        if entry["name"] not in allowed_names:
            continue
        best_distance = 128
        for view in views:
            query = image_hashes(view)
            full_distance = (int(query["hash"], 16) ^ int(entry["hash"], 16)).bit_count()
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


def _normalize(text):
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def _read_title(image):
    """Use optional local Tesseract OCR; it runs on CPU and sends no image away."""
    try:
        import pytesseract
    except ImportError:
        return "", 0.0
    strip = image.convert("RGB").crop((0, 0, image.width, max(1, int(image.height * 0.16))))
    try:
        data = pytesseract.image_to_data(strip, config="--psm 7", output_type=pytesseract.Output.DICT)
    except (OSError, RuntimeError):
        return "", 0.0
    words = [word for word in data.get("text", []) if word.strip()]
    confidences = [float(value) for value in data.get("conf", []) if str(value).replace(".", "", 1).isdigit()]
    return " ".join(words), (sum(confidences) / len(confidences) / 100 if confidences else 0.0)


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
