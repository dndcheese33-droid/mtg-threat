"""Name-independent gradient-window training for the offline scanner benchmark."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from PIL import Image
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.svm import LinearSVC
from threadpoolctl import threadpool_limits

from art_match import ROOT
from evaluate_boards import iou
from joint_scanner_trial import PROFILES, render_trial_frame
from scanner_benchmark import Prediction, measure
from train_board_detector import split_prints, visible_boxes


WINDOW = (40, 56)
CELL = 8
BINS = 9
ROWS, COLS = WINDOW[1] // CELL - 1, WINDOW[0] // CELL - 1
TRAIN_SEED = 711983
WORK = ROOT / ".cache/scanner-window-v1"


def gradient_blocks(gray):
    height, width = gray.shape
    rows, columns = height // CELL, width // CELL
    dx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=1)
    dy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=1)
    magnitude, angle = cv2.cartToPolar(dx, dy, angleInDegrees=True)
    bins = ((angle % 180) * (BINS / 180)).astype(np.int32).clip(0, BINS - 1)
    cell_row = np.arange(rows * CELL)[:, None] // CELL
    cell_col = np.arange(columns * CELL)[None, :] // CELL
    indices = BINS * (cell_row * columns + cell_col) + bins[:rows * CELL, :columns * CELL]
    cells = np.bincount(indices.ravel(), weights=magnitude[:rows * CELL, :columns * CELL].ravel(),
                        minlength=rows * columns * BINS).reshape(rows, columns, BINS).astype(np.float32)
    blocks = np.concatenate([cells[y:rows - 1 + y, x:columns - 1 + x]
                             for y in (0, 1) for x in (0, 1)], axis=2)
    blocks /= np.sqrt(np.sum(blocks * blocks, axis=2, keepdims=True) + 1.)
    return blocks


def pixel_box(box, width, height):
    x, y, w, h = box
    return (x * width, y * height, w * width, h * height)


def window_crop(gray, box):
    x, y, w, h = box
    # The same model covers landscape windows by rotating those crops.
    part = cv2.getRectSubPix(gray, (max(2, round(w)), max(2, round(h))), (x + w / 2, y + h / 2))
    if w > h:
        part = cv2.rotate(part, cv2.ROTATE_90_CLOCKWISE)
    return cv2.resize(part, WINDOW, interpolation=cv2.INTER_AREA)


def jitter(box, rng):
    x, y, w, h = box
    dw, dh = rng.uniform(.92, 1.12, 2)
    dx, dy = rng.uniform(-.055, .055, 2)
    return x + w * ((1 - dw) / 2 + dx), y + h * ((1 - dh) / 2 + dy), w * dw, h * dh


def training_images(records, count):
    for index in range(count):
        frame, _, quads, _, _ = render_trial_frame(records, TRAIN_SEED + index, PROFILES[index % len(PROFILES)])
        truth = visible_boxes(quads, frame.size)
        yield cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2GRAY), truth


def training_patches(frames):
    rng = np.random.default_rng(TRAIN_SEED + 1)
    positives, negatives = [], []
    for gray, boxes in frames:
        height, width = gray.shape
        for box in boxes:
            original = pixel_box(box, width, height)
            for positive in [original] + [jitter(original, rng) for _ in range(4)]:
                positives.append(gradient_blocks(window_crop(gray, positive)).ravel())
        if not boxes:
            continue
        for _ in range(36):
            _, _, w, h = boxes[int(rng.integers(len(boxes)))]
            x, y = rng.random(2) * [1 - w, 1 - h]
            negative = (x, y, w, h)
            if max(iou(negative, target) for target in boxes) >= .28:
                continue
            negatives.append(gradient_blocks(window_crop(gray, pixel_box(negative, width, height))).ravel())
    return np.vstack(positives + negatives), np.r_[np.ones(len(positives)), np.zeros(len(negatives))]


def train(records, count):
    data, labels = training_patches(training_images(records, count))
    model = LinearSVC(C=.015, class_weight="balanced", dual="auto", max_iter=1600, random_state=TRAIN_SEED)
    model.fit(data, labels)
    return np.r_[model.coef_.ravel(), model.intercept_].astype(np.float32)


def suppress(proposals, maximum, overlap):
    kept = []
    for confidence, box in sorted(proposals, key=lambda item: item[0], reverse=True):
        if all(iou(box, previous[1]) <= overlap for previous in kept):
            kept.append((confidence, box))
        if len(kept) >= maximum:
            break
    return kept


class LearnedWindowLocator:
    """Scan native HOG response maps over both orientations and multiple scales."""

    def __init__(self, coefficients):
        self.weights = coefficients[:-1].reshape(ROWS, COLS, 4 * BINS).transpose(2, 0, 1)
        self.bias = coefficients[-1]

    def candidates(self, frame, minimum=-.25, maximum=20, overlap=.37):
        gray = cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2GRAY)
        proposals = []
        for turned, source in enumerate((gray, cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE))):
            height, width = source.shape
            scale_base = min(width, height)
            for height_part in (.30, .40, .51, .64):
                h = height_part * scale_base
                for ratio in (.69, .83, 1.0):
                    w = ratio * h
                    scaled_width = int(round(width * WINDOW[0] / w))
                    scaled_height = int(round(height * WINDOW[1] / h))
                    if scaled_width < WINDOW[0] or scaled_height < WINDOW[1]:
                        continue
                    scaled = cv2.resize(source, (scaled_width, scaled_height), interpolation=cv2.INTER_LINEAR)
                    blocks = gradient_blocks(scaled)
                    windows = np.lib.stride_tricks.sliding_window_view(blocks, (ROWS, COLS), axis=(0, 1))
                    values = np.einsum("ijabc,abc->ij", windows, self.weights) + self.bias
                    maxima = values >= cv2.dilate(values, np.ones((3, 3), np.uint8))
                    for y, x in np.argwhere((values >= minimum) & maxima):
                        sx, sy = CELL * x / scaled_width, CELL * y / scaled_height
                        sw, sh = WINDOW[0] / scaled_width, WINDOW[1] / scaled_height
                        box = (sy, 1 - sx - sw, sh, sw) if turned else (sx, sy, sw, sh)
                        proposals.append((float(values[y, x]), box))
        return suppress(proposals, maximum, overlap)


def candidate_features(gray, candidate):
    confidence, box = candidate
    height, width = gray.shape
    pixel_bounds = pixel_box(box, width, height)
    crop = window_crop(gray, pixel_bounds)
    _, _, w, h = pixel_bounds
    # Contrast statistics and the boundary cells help distinguish an entire
    # card from a window that only captures its artwork or a mat decoration.
    border = np.concatenate((crop[0], crop[-1], crop[1:-1, 0], crop[1:-1, -1]))
    stats = (confidence, w / min(width, height), h / min(width, height),
             min(w, h) / max(w, h), crop.mean() / 255, crop.std() / 255,
             border.mean() / 255, border.std() / 255)
    return np.r_[stats, gradient_blocks(crop).ravel()]


class VerifiedWindows:
    """Train a separate localization-quality regressor on detector proposals."""

    def __init__(self, locator, verifier, threshold, refinement=None):
        self.locator = locator
        self.verifier = verifier
        self.threshold = threshold
        self.refinement = refinement

    def scored(self, frame):
        candidates = self.locator.candidates(frame, minimum=-.28, maximum=36, overlap=.49)
        if not candidates:
            return []
        gray = cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2GRAY)
        vectors = [candidate_features(gray, item) for item in candidates]
        quality = self.verifier.predict(vectors)
        boxes = [box for _, box in candidates]
        if self.refinement is not None:
            corrected = self.refinement.predict(vectors)
            boxes = [adjusted_box(box, delta) for box, delta in zip(boxes, corrected)]
        return suppress([(float(score), box) for score, box in zip(quality, boxes)], 24, .38)

    def locate(self, frame):
        candidates = self.scored(frame)
        for confidence, box in candidates:
            if confidence < self.threshold:
                continue
            x, y, w, h = pixel_box(box, *frame.size)
            crop = frame.crop((round(x), round(y), round(x + w), round(y + h)))
            if crop.width > crop.height:
                crop = crop.transpose(Image.Transpose.ROTATE_270)
            yield {"bbox": box, "image": crop, "support": confidence}


def adjusted_box(box, correction):
    x, y, w, h = box
    left, top, right, bottom = np.clip(correction, -.24, .24)
    x0, y0, x1, y1 = np.clip((x + left * w, y + top * h, x + w + right * w, y + h + bottom * h), 0., 1.)
    return float(x0), float(y0), float(x1 - x0), float(y1 - y0)


def relative_offsets(box, target):
    x, y, w, h = box
    tx, ty, tw, th = target
    return np.clip(((tx - x) / w, (ty - y) / h, (tx + tw - x - w) / w, (ty + th - y - h) / h), -.24, .24)


def verify_windows(records, locator, count=36, *, refine=False):
    from scanner_benchmark import score

    training, targets, refined, offsets = [], [], [], []
    new_seed = TRAIN_SEED + 2903
    for index in range(count):
        frame, _, quads, _, _ = render_trial_frame(records, new_seed + index, PROFILES[index % len(PROFILES)])
        boxes = visible_boxes(quads, frame.size)
        gray = cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2GRAY)
        for item in locator.candidates(frame, minimum=-.28, maximum=36, overlap=.49):
            vector = candidate_features(gray, item)
            overlap, target = max(((iou(item[1], box), box) for box in boxes), default=(0., None))
            training.append(vector)
            targets.append(overlap)
            if refine and overlap >= .28:
                refined.append(vector)
                offsets.append(relative_offsets(item[1], target))
    model = ExtraTreesRegressor(n_estimators=36, max_depth=12, max_features=.36,
                               min_samples_leaf=3, random_state=643, n_jobs=1)
    model.fit(training, targets, sample_weight=[1 + 2 * float(target >= .5) for target in targets])
    refinement = None
    if refine:
        refinement = ExtraTreesRegressor(n_estimators=36, max_depth=12, max_features=.42,
                                         min_samples_leaf=3, random_state=3117, n_jobs=1)
        refinement.fit(refined, offsets)
    verified = VerifiedWindows(locator, model, 0., refinement)
    calibration = []
    for index in range(12):
        frame, _, quads, _, _ = render_trial_frame(records, new_seed + 1011 + index, PROFILES[index % len(PROFILES)])
        truth = [("", box) for box in visible_boxes(quads, frame.size)]
        calibration.append((truth, verified.scored(frame)))
    choices = []
    for threshold in (.37, .42, .47, .52, .57, .62, .67):
        rows = [score(truth, [Prediction(box) for confidence, box in proposals if confidence >= threshold])
                for truth, proposals in calibration]
        matched = sum(row["detected"] for row in rows)
        spurious = sum(row["false_boxes"] for row in rows)
        choices.append((matched - spurious, matched, -spurious, threshold))
    verified.threshold = max(choices)[-1]
    return verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boards", type=int, default=96)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--refine", action="store_true")
    parser.add_argument("--verifier-boards", type=int, default=36)
    parser.add_argument("--output", type=Path, default=WORK / "dev.json")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    records = split_prints()
    started = perf_counter()
    model = train(records["train"], args.boards)
    locator = LearnedWindowLocator(model)
    if args.verify or args.refine:
        checked = verify_windows(records["train"], locator, args.verifier_boards, refine=args.refine)
        predictor = lambda image: (Prediction(item["bbox"]) for item in checked.locate(image))
    else:
        predictor = lambda image: (Prediction(box) for _, box in locator.candidates(image))
    training_seconds = perf_counter() - started
    report = measure(records["dev"], "dev", predictor)
    if args.verify or args.refine:
        report["confirmation_threshold"] = checked.threshold
        report["verifier_boards"] = args.verifier_boards
        report["refinement"] = args.refine
    report["train_boards"] = args.boards
    report["train_seconds"] = round(training_seconds, 3)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    np.save(args.output.with_suffix(".npy"), model)
    print(json.dumps({key: value for key, value in report.items() if key != "scenes"}), flush=True)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
