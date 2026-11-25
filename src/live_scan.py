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
from recognize import identify_image, rank_image  # noqa: E402
from combo_engine import analyze_board, load_index  # noqa: E402
from value_synergy import local_metadata, print_value, value_synergy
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


class ReplayFrameSource(FrameSource):
    """Repeat a saved frame through the preview controls without a camera."""

    def __init__(self, cv2, path):
        source = ImageFileFrameSource(cv2, path)
        self.frame = source.read()

    def read(self):
        return self.frame


class PreviewWindow:
    """Display OpenCV frames using SDL, which works with headless OpenCV wheels."""

    def __init__(self):
        import pygame

        self.gui = pygame
        self.gui.display.init()
        self.gui.display.set_caption("Table Threat")
        self.surface = None

    def show(self, bgr):
        height, width = bgr.shape[:2]
        scale = min(1, 1100 / width, 760 / height)
        size = (round(width * scale), round(height * scale))
        if self.surface is None or self.surface.get_size() != size:
            self.surface = self.gui.display.set_mode(size)
        image = self.gui.image.frombuffer(bgr.tobytes(), (width, height), "BGR")
        if size != (width, height):
            image = self.gui.transform.smoothscale(image, size)
        self.surface.blit(image, (0, 0))
        self.gui.display.flip()
        key = ""
        for event in self.gui.event.get():
            if event.type == self.gui.QUIT:
                return "q"
            if event.type == self.gui.KEYDOWN:
                key = event.unicode.lower()
        return key

    def close(self):
        self.gui.display.quit()


def box_overlap(left, right):
    x, y, w, h = left
    a, b, c, d = right
    area = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
    return area / max(1, w * h + c * d - area)


def track_boxes(previous, boxes, signatures=None):
    available = list(previous)
    tracks = []
    if signatures is None:
        signatures = [None] * len(boxes)
    for box, signature in zip(boxes, signatures):
        overlap, index = max(((box_overlap(box, track["box"]), i) for i, track in enumerate(available)), default=(0, -1))
        old = available.pop(index) if overlap >= .50 else {}
        old_image = old.get("signature")
        changed = bool(signature and old_image and
                       sum(abs(a - b) for a, b in zip(signature, old_image)) / len(signature) > 14)
        stable = overlap >= .76 and not changed
        tracks.append({
            "box": box,
            "signature": signature,
            "stable": old.get("stable", 0) + 1 if stable else 1,
            "name": old.get("name", "") if stable else "",
            "last": old.get("last", 0) if stable else 0,
        })
    return tracks


def scan_regions(frame, cv2, full_resolution):
    from detect_cards import detect_cards

    height, width = frame.shape[:2]
    scale = min(1, 720 / max(height, width))
    detection_frame = cv2.resize(frame, None, fx=scale, fy=scale) if scale < 1 and not full_resolution else frame
    pil = Image.fromarray(cv2.cvtColor(detection_frame, cv2.COLOR_BGR2RGB))
    return [(tuple(round(value * length) for value, length in zip(card["bbox"], (width, height, width, height))), card["image"])
            for card in detect_cards(pil) if card["detected"]]


def annotate_tracks(frame, tracks, cv2):
    display = frame.copy()
    for track in tracks:
        x, y, w, h = track["box"]
        name = track["name"]
        color = (40, 220, 100) if name else (60, 191, 255)
        cv2.rectangle(display, (x, y), (x+w, y+h), color, 2)
        cv2.putText(display, name or "Unrecognized", (x, max(20, y-4)), cv2.FONT_HERSHEY_SIMPLEX, .6, color, 2)
    found = len(tracks)
    named = sum(bool(track["name"]) for track in tracks)
    cv2.putText(display, f"{found} cards found, {named} identified", (12, 26), cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 2)
    return display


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
    sources.add_argument("--replay", help="repeat a saved image through the preview controls; no camera access")
    parser.add_argument("--camera-device", type=int, default=0, help="camera device index used only with --camera")
    parser.add_argument("--output-dir", default=str(ROOT / ".cache" / "live_scan"))
    args = parser.parse_args()
    try:
        import cv2
    except ImportError as error:
        raise SystemExit("Install OpenCV and NumPy to use the local webcam scanner.") from error

    if args.image or args.folder:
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
                index = load_index(index_path) if index_path.exists() else {}
                combo_result = analyze_board(recognized, index=index)
                role_path = ROOT / "data" / "role_index.json"
                roles = json.loads(role_path.read_text(encoding="utf-8")) if role_path.exists() else {}
                scores = role_scores(recognized, roles, complete_combos=combo_result["complete"])
                print(f"Frame {frame_number}: " + ", ".join(name or "unrecognized" for name in names))
                print(f"Complete combos: {len(combo_result['complete'])}; near-combos: {len(combo_result['near'])}")
                print(f"Combo score: {min(10, 5 * len(combo_result['complete']) + 2 * len(combo_result['near']))}/10; stax score: {scores['stax']}/10")
                cards, metadata = local_metadata()
                print_value(value_synergy(recognized, cards, roles, metadata, index.get("by_card", {})))
                print(threat_explanation(recognized, roles, combo_result["complete"], combo_result["near"]))
                print(f"Annotated image: {output_path}")
            if frame_number == 0:
                raise ValueError("Frame source contained no readable images.")
        finally:
            source.close()
        return

    source = CameraFrameSource(cv2, args.camera_device) if args.camera else ReplayFrameSource(cv2, args.replay)
    window = None
    tracks = []
    captured_frame = None
    next_detection = 0
    try:
        window = PreviewWindow()
        while True:
            if captured_frame is None:
                frame = source.read()
                if frame is None:
                    raise SystemExit("Webcam frame could not be read.")
                now = time.monotonic()
                if now >= next_detection:
                    regions = scan_regions(frame, cv2, full_resolution=False)
                    tracks = track_boxes(tracks, [box for box, _ in regions], [
                        crop.convert("L").resize((8, 8), Image.Resampling.BILINEAR).tobytes() for _, crop in regions
                    ])
                    for track, (_, crop) in zip(tracks, regions):
                        if track["stable"] >= 3 and not track["name"] and now - track["last"] >= 1.2:
                            from art_match import image_matches
                            matches = image_matches([crop])
                            if len(matches) >= 2 and matches[0][1] >= .80 and matches[0][1] - matches[1][1] >= .025:
                                track["name"] = matches[0][0]
                            track["last"] = now
                            break
                    next_detection = now + .27
                image = annotate_tracks(frame, tracks, cv2)
                instructions = "C: capture | Q: quit"
            else:
                image = annotate_tracks(captured_frame, tracks, cv2)
                instructions = "A: correct and analyze | R: resume | Q: quit"
            cv2.putText(image, instructions, (12, 52), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2)
            key = window.show(image)
            time.sleep(.02)
            if key == "q":
                return
            if key == "c" and captured_frame is None:
                captured_frame = frame.copy()
                tracks = []
                for box, crop in scan_regions(captured_frame, cv2, full_resolution=True):
                    result = rank_image(crop) or {}
                    tracks.append({"box": box, "name": result.get("name", ""), "candidates": result.get("candidates", [])})
            elif key == "r" and captured_frame is not None:
                captured_frame = None
                tracks = []
                next_detection = 0
            elif key == "a" and captured_frame is not None:
                analyze_capture(tracks)
    finally:
        source.close()
        if window is not None:
            window.close()



def analyze_capture(tracks):
    names = []
    catalog, _ = local_metadata()
    for i, track in enumerate(tracks, 1):
        guesses = [candidate["name"] for candidate in track["candidates"]]
        value = input(f"Card {i} [{track['name'] or 'unrecognized'}] ({' | '.join(guesses)}), or enter a name fragment: ").strip()
        if value and value not in catalog:
            matches = [name for name in catalog if value.casefold() in name.casefold()][:10]
            if len(matches) == 1:
                value = matches[0]
            elif matches:
                print(" | ".join(f"{j}. {name}" for j, name in enumerate(matches, 1)))
                option = input("Select number or leave blank: ").strip()
                value = matches[int(option)-1] if option.isdigit() and 1 <= int(option) <= len(matches) else ""
        if value in catalog or track["name"]:
            names.append(value if value in catalog else track["name"])
    extra = input("Additional exact card names, separated by |: ").strip()
    names.extend(name for term in extra.split("|") if (name := term.strip()) in catalog)
    life = input("Life totals, comma separated: ").strip()
    hand = input("Hand sizes, comma separated: ").strip()
    tokens = input("Tokens and counts: ").strip()
    counters = input("Counters and counts: ").strip()

    index_path = ROOT / "data" / "combo_index.json"
    index = load_index(index_path) if index_path.exists() else {}
    combo_result = analyze_board(names, index=index)
    role_path = ROOT / "data" / "role_index.json"
    roles = json.loads(role_path.read_text(encoding="utf-8")) if role_path.exists() else {}
    scores = role_scores(names, roles, complete_combos=combo_result["complete"])
    print(f"Life: {life or 'not entered'}; hand: {hand or 'not entered'}; tokens: {tokens or 'none'}; counters: {counters or 'none'}")
    print(f"Complete combos: {len(combo_result['complete'])}; near-combos: {len(combo_result['near'])}")
    print(f"Combo score: {min(10, 5 * len(combo_result['complete']) + 2 * len(combo_result['near']))}/10")
    print(f"Stax score: {scores['stax']}/10")
    cards, metadata = local_metadata()
    print_value(value_synergy(names, cards, roles, metadata, index.get("by_card", {}), tokens))
    print(threat_explanation(names, roles, combo_result["complete"], combo_result["near"]))
    for warning in life_interaction_warnings(names, roles):
        print("Interaction warning: " + warning)


if __name__ == "__main__":
    main()
