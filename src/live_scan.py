"""Local webcam scanner that freezes a stable frame for manual correction."""

import argparse
import json
import sys
import time
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "recognition"))
sys.path.insert(0, str(ROOT / "src" / "scoring"))
from recognize import identify_image  # noqa: E402
from combo_engine import analyze_board  # noqa: E402
from roles import life_interaction_warnings, role_scores, threat_explanation  # noqa: E402


def find_card_boxes(frame, cv2):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 45, 130)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    frame_area = frame.shape[0] * frame.shape[1]
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < frame_area * 0.008:
            continue
        x, y, width, height = cv2.boundingRect(contour)
        ratio = width / max(height, 1)
        if 0.42 <= ratio <= 0.82 or 1.2 <= ratio <= 2.4:
            boxes.append((x, y, width, height, area))
    boxes.sort(key=lambda item: (item[1], item[0]))
    filtered = []
    for box in boxes:
        x, y, width, height, _ = box
        if any(abs(x - bx) < min(width, bw) * 0.35 and abs(y - by) < min(height, bh) * 0.35 for bx, by, bw, bh, _ in filtered):
            continue
        filtered.append(box)
    return [(x, y, width, height) for x, y, width, height, _ in filtered[:20]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--stable-seconds", type=float, default=1.5)
    args = parser.parse_args()
    try:
        import cv2
        import numpy as np
    except ImportError as error:
        raise SystemExit("Install OpenCV and NumPy to use the local webcam scanner.") from error

    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        raise SystemExit("Could not open the selected webcam.")
    previous = None
    stable_since = None
    frozen = None
    try:
        while True:
            ok, frame = camera.read()
            if not ok:
                raise SystemExit("Webcam frame could not be read.")
            small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 64))
            now = time.monotonic()
            stable = previous is not None and float(np.mean(cv2.absdiff(previous, small))) < 2.5
            stable_since = stable_since if stable else None
            if stable and stable_since is None:
                stable_since = now
            shown = frame.copy()
            boxes = find_card_boxes(frame, cv2)
            for x, y, width, height in boxes:
                cv2.rectangle(shown, (x, y), (x + width, y + height), (40, 220, 100), 2)
            cv2.putText(shown, "Hold still; scanning for a stable frame", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, .7, (255, 255, 255), 2)
            cv2.imshow("Table Threat — live scan", shown)
            key = cv2.waitKey(20) & 0xFF
            if key == ord("q"):
                return
            if stable_since is not None and now - stable_since >= args.stable_seconds:
                frozen = frame.copy()
                break
            previous = small
    finally:
        camera.release()
        cv2.destroyWindow("Table Threat — live scan")

    boxes = find_card_boxes(frozen, cv2)
    annotated = frozen.copy()
    if not boxes:
        boxes = [(0, 0, frozen.shape[1], frozen.shape[0])]
    names = []
    for number, (x, y, width, height) in enumerate(boxes, start=1):
        crop = frozen[y:y + height, x:x + width]
        pil_image = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        try:
            name = identify_image(pil_image)["name"]
        except LookupError:
            name = ""
        cv2.rectangle(annotated, (x, y), (x + width, y + height), (40, 220, 100), 3)
        cv2.putText(annotated, name or f"Card {number}", (x, max(22, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2)
        names.append(name)
    cv2.imshow("Table Threat — frozen frame (press any key)", annotated)
    cv2.waitKey(0)
    cv2.destroyAllWindows()

    print("Detected names: " + ", ".join(name or "unrecognized" for name in names))
    correction = input("Correct card names, comma separated (blank keeps recognized names): ").strip()
    if correction:
        names = [name.strip() for name in correction.split(",") if name.strip()]
    names = [name for name in names if name]
    life = input("Life totals, comma separated: ").strip()
    hand = input("Hand sizes, comma separated: ").strip()
    tokens = input("Tokens and counts: ").strip()
    counters = input("Counters and counts: ").strip()

    index_path = ROOT / "data" / "combo_index.json"
    combo_result = analyze_board(names, index_path=index_path) if index_path.exists() else {"complete": [], "near": []}
    role_path = ROOT / "data" / "role_index.json"
    roles = json.loads(role_path.read_text(encoding="utf-8")) if role_path.exists() else {}
    scores = role_scores(names, roles)
    print(f"Life: {life or 'not entered'}; hand: {hand or 'not entered'}; tokens: {tokens or 'none'}; counters: {counters or 'none'}")
    print(f"Complete combos: {len(combo_result['complete'])}; near-combos: {len(combo_result['near'])}")
    print(f"Combo score: {min(10, 5 * len(combo_result['complete']) + 2 * len(combo_result['near']))}/10")
    print(f"Value score: unavailable; stax score: {scores['stax']}/10")
    print(threat_explanation(names, roles, combo_result["complete"], combo_result["near"]))
    for warning in life_interaction_warnings(names, roles):
        print("Interaction warning: " + warning)


if __name__ == "__main__":
    main()
