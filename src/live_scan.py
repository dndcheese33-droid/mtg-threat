"""Local frame scanner with fixture sources and an explicitly enabled camera source."""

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
    edge_boxes = [(x, y, width, height) for x, y, width, height, _ in filtered[:20]]

    # Sleeve edges are more reliable than external Canny contours on a colored
    # playmat. Keep this as a fallback so ordinary image fixtures still use the
    # original contour detector unless several card-sized regions are visible.
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    light_sleeves = cv2.inRange(hsv, (0, 0, 175), (180, 80, 255))
    close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    light_sleeves = cv2.morphologyEx(
        light_sleeves, cv2.MORPH_CLOSE, close_kernel, iterations=2
    )
    sleeve_contours, _ = cv2.findContours(
        light_sleeves, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    sleeve_boxes = []
    margin_x, margin_y = max(8, int(frame.shape[1] * 0.01)), max(8, int(frame.shape[0] * 0.01))
    for contour in sleeve_contours:
        area = cv2.contourArea(contour)
        if area < frame_area * 0.002 or area > frame_area * 0.10:
            continue
        x, y, width, height = cv2.boundingRect(contour)
        ratio = width / max(height, 1)
        if not 0.35 <= ratio <= 1.5:
            continue
        if (
            x < margin_x or y < margin_y
            or x + width > frame.shape[1] - margin_x
            or y + height > frame.shape[0] - margin_y
        ):
            continue
        sleeve_boxes.append((x, y, width, height))

    sleeve_boxes.sort(key=lambda box: (box[1], box[0]))
    if len(sleeve_boxes) >= 4:
        return sleeve_boxes[:20]
    return edge_boxes


class FrameSource:
    """Common pull interface for camera and fixture-backed image sources."""

    is_live = False
    current_name = "frame"

    def read(self):
        raise NotImplementedError

    def close(self):
        pass


class ImageFileFrameSource(FrameSource):
    def __init__(self, cv2, path):
        self.cv2 = cv2
        self.path = Path(path)
        self.current_name = self.path.stem
        self._read = False

    def read(self):
        if self._read:
            return None
        self._read = True
        frame = self.cv2.imread(str(self.path))
        if frame is None:
            raise ValueError(f"Could not read image fixture: {self.path}")
        return frame


class FolderFrameSource(FrameSource):
    EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

    def __init__(self, cv2, folder):
        self.cv2 = cv2
        self.folder = Path(folder)
        if not self.folder.is_dir():
            raise ValueError(f"Image folder does not exist: {self.folder}")
        self.paths = sorted(path for path in self.folder.iterdir() if path.suffix.lower() in self.EXTENSIONS)
        if not self.paths:
            raise ValueError(f"No supported images found in: {self.folder}")
        self._position = 0

    def read(self):
        while self._position < len(self.paths):
            path = self.paths[self._position]
            self._position += 1
            self.current_name = path.stem
            frame = self.cv2.imread(str(path))
            if frame is not None:
                return frame
        return None


class CameraFrameSource(FrameSource):
    """The camera is opened only when the caller explicitly selects --camera."""

    is_live = True

    def __init__(self, cv2, device):
        self.capture = cv2.VideoCapture(device)
        if not self.capture.isOpened():
            self.capture.release()
            raise RuntimeError("Could not open the selected webcam.")

    def read(self):
        ok, frame = self.capture.read()
        return frame if ok else None

    def close(self):
        self.capture.release()


def _scan_fixture_frame(frame, cv2, Image, output_path):
    """Process one saved fixture without opening a camera or GUI window."""
    boxes = find_card_boxes(frame, cv2)
    if not boxes:
        boxes = [(0, 0, frame.shape[1], frame.shape[0])]
    annotated = frame.copy()
    names = []
    for number, (x, y, width, height) in enumerate(boxes, start=1):
        crop = frame[y:y + height, x:x + width]
        pil_image = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        try:
            name = identify_image(pil_image)["name"]
        except LookupError:
            name = ""
        cv2.rectangle(annotated, (x, y), (x + width, y + height), (40, 220, 100), 3)
        cv2.putText(annotated, name or f"Card {number}", (x, max(22, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2)
        names.append(name)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), annotated):
        raise OSError(f"Could not write annotated fixture output: {output_path}")
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--camera", action="store_true", help="opt in to a live webcam source")
    sources.add_argument("--image", help="scan one local image fixture")
    sources.add_argument("--folder", help="scan local image fixtures from a folder")
    parser.add_argument("--camera-device", type=int, default=0, help="camera device index used only with --camera")
    parser.add_argument("--stable-seconds", type=float, default=1.5)
    parser.add_argument("--output-dir", default=str(ROOT / ".cache" / "live_scan"))
    args = parser.parse_args()
    try:
        import cv2
        import numpy as np
    except ImportError as error:
        raise SystemExit("Install OpenCV and NumPy to use the local webcam scanner.") from error

    if not args.camera:
        source = ImageFileFrameSource(cv2, args.image) if args.image else FolderFrameSource(cv2, args.folder)
        output_dir = Path(args.output_dir).resolve()
        try:
            output_dir.relative_to(ROOT)
        except ValueError as error:
            raise ValueError("Fixture output directory must stay inside the project") from error
        try:
            frame_number = 0
            while True:
                frame = source.read()
                if frame is None:
                    break
                frame_number += 1
                output_path = output_dir / f"{source.current_name}_annotated.png"
                names = _scan_fixture_frame(frame, cv2, Image, output_path)
                recognized = [name for name in names if name]
                index_path = ROOT / "data" / "combo_index.json"
                combo_result = analyze_board(recognized, index_path=index_path) if index_path.exists() else {"complete": [], "near": []}
                role_path = ROOT / "data" / "role_index.json"
                roles = json.loads(role_path.read_text(encoding="utf-8")) if role_path.exists() else {}
                scores = role_scores(recognized, roles)
                print(f"Frame {frame_number}: " + ", ".join(name or "unrecognized" for name in names))
                print(f"Complete combos: {len(combo_result['complete'])}; near-combos: {len(combo_result['near'])}")
                print(f"Combo score: {min(10, 5 * len(combo_result['complete']) + 2 * len(combo_result['near']))}/10; value score: unavailable; stax score: {scores['stax']}/10")
                print(threat_explanation(recognized, roles, combo_result["complete"], combo_result["near"]))
                print(f"Annotated image: {output_path}")
            if frame_number == 0:
                raise ValueError("Frame source contained no readable images.")
        finally:
            source.close()
        return

    source = CameraFrameSource(cv2, args.camera_device)
    previous = None
    stable_since = None
    frozen = None
    try:
        while True:
            frame = source.read()
            if frame is None:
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
        source.close()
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
