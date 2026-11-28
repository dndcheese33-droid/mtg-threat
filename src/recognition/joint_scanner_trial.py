"""Train detector and identity verifiers on shared procedurally transformed boards."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from PIL import Image
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from art_match import POPCOUNT, ROOT, descriptor
from augment_art import render_board
from detect_cards import detect_cards
from evaluate_boards import assigned, iou
from rotated_proposals import rotated_proposals
from train_board_detector import features, split_prints, visible_boxes


WIDTHS = (72, 110, 154)
PROFILES = ("mixed", "grid", "partial", "textured")
DEV_SEED = 155039
TEST_SEED = 326351
IOU = .5
TEMPLATE_SECTIONS = {
    "title": (.08, .055, .86, .13),
    "art": (.10, .145, .90, .52),
    "type_line": (.08, .52, .88, .585),
    "rules": (.10, .585, .90, .895),
}
UNIT_QUAD = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])


def appearance(image, rng, mode, occlusions=None):
    rgb = np.array(image.resize((160, 224), Image.Resampling.LANCZOS))
    rgb = np.uint8(np.clip(rgb * rng.uniform(.76, 1.23, (1, 1, 3)) + rng.uniform(-18, 18), 0, 255))
    if mode in ("mixed", "partial") and rng.random() < .38:
        w, h = (int(v) for v in rng.integers((40, 22), (118, 87)))
        x, y = (int(v) for v in rng.integers((0, 0), (160 - w + 1, 224 - h + 1)))
        rgb[y:y + h, x:x + w] = rng.integers(35, 105, 3)
        if occlusions is not None:
            occlusions.append((x / 160, y / 224, (x + w) / 160, (y + h) / 224))
    return Image.fromarray(rgb)


def camera_texture(board, quads, rng, mode):
    height, width = board.shape[:2]
    mask = np.zeros((height, width), np.uint8)
    for quad in quads:
        cv2.fillConvexPoly(mask, np.int32(quad), 255)
    if mode in ("mixed", "textured"):
        coarse = rng.integers(12, 245, (max(2, height // 39), max(2, width // 39), 3), dtype=np.uint8)
        texture = cv2.resize(coarse, (width, height), interpolation=cv2.INTER_CUBIC)
        mixed = cv2.addWeighted(board, .61, texture, .39, 0)
        cv2.copyTo(mixed, cv2.bitwise_not(mask), board)
    if mode in ("mixed", "grid"):
        # Sparse convolution simulates a blurred sampling grid before encoding.
        spacing = int(rng.integers(2, 5))
        kernel = np.zeros((2 * spacing + 1, 2 * spacing + 1), np.float32)
        kernel[::spacing, ::spacing] = 1 / 9
        filtered = cv2.filter2D(board, -1, kernel)
        board = cv2.addWeighted(board, .55, filtered, .45, 0)
    return board


def section_vector(image):
    pixels = np.asarray(image.convert("L").resize((160, 224), Image.Resampling.BILINEAR))
    values = []
    for left, top, right, bottom in TEMPLATE_SECTIONS.values():
        region = pixels[round(224 * top):round(224 * bottom), round(160 * left):round(160 * right)]
        small = cv2.resize(region, (8, 6), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
        centered = small - small.mean()
        values.append(centered / max(4., float(np.linalg.norm(centered))))
    return np.asarray(values)


def gallery(records, use_sections=False):
    reference = []
    section_rows = []
    for printing, name, _, _, path in records:
        with Image.open(path) as image:
            reference.append((printing, name, descriptor(image)))
            if use_sections:
                section_rows.append(section_vector(image))
    names = np.array([name for _, name, _ in reference], dtype=object)
    matrix = np.frombuffer(b"".join(vector for _, _, vector in reference), np.uint8).reshape(-1, 52)
    return names, matrix, np.asarray(section_rows) if use_sections else None


def expanded_training(parts, manifest):
    """Add a bounded clean-image snapshot without putting new images in the holdout."""
    if manifest is None:
        return parts["train"]
    denied = {row[1] for split in ("dev", "test") for row in parts[split]}
    older = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf8"))
    denied.update(row[1] for split in ("dev", "final") for row in older[split])
    denied.update(row["name"] for row in json.loads((ROOT / "data/test-labels.json").read_text(encoding="utf8")))
    reserved = [int(row[3], 16) for split in ("dev", "test") for row in parts[split]]
    known_ids = {row[0] for split in parts.values() for row in split}
    folder = ROOT / ".cache/hf-mtg-identity-sample"
    accepted = []
    for row in json.loads(manifest.read_text(encoding="utf8")):
        printing, name = row["id"], row["name"]
        path = folder / f"{printing}.jpg"
        if printing in known_ids or name in denied or not path.is_file():
            continue
        with Image.open(path) as image:
            fingerprint = descriptor(image)[:32]
        if any((int.from_bytes(fingerprint) ^ item).bit_count() <= 30 for item in reserved):
            continue
        accepted.append((printing, name, None, fingerprint.hex(), path))
        known_ids.add(printing)
        if len(accepted) >= 250:
            break
    return parts["train"] + accepted


def ranked(crop, references):
    names, matrix, sections = references
    views = (crop, crop.transpose(Image.Transpose.ROTATE_180))
    results = []
    for image in views:
        vector = np.frombuffer(descriptor(image), np.uint8)
        disagreement = POPCOUNT[matrix[:, :40] ^ vector[:40]]
        art = 1 - disagreement[:, :32].sum(axis=1) / 256
        frame = 1 - disagreement[:, 32:].sum(axis=1) / 64
        color = 1 - np.abs(matrix[:, 40:].astype(np.int16) - vector[40:]).sum(axis=1) / 1530
        values = [art, frame, color]
        if sections is not None:
            similarities = np.einsum("nsc,sc->ns", sections, section_vector(image))
            values.append(np.sort(similarities, axis=1)[:, 1:].mean(axis=1))
        results.append(np.column_stack(values))
    feature_matrix = np.stack(results)
    standard = feature_matrix[:, :, :3] @ [.62, .23, .15]
    best_angle = np.argmax(standard, axis=0)
    columns = np.arange(len(names))
    selected = np.argsort(-standard[best_angle, columns], kind="stable")[:12]
    return [(names[index], feature_matrix[best_angle[index], index]) for index in selected]


def fit_id_rows(rows, label):
    return [(vector, name == label) for name, vector in rows]


def annotated_regions(board, cards, sleeve_quads, content_quads, occlusions):
    height, width = board.shape[:2]
    hidden = np.zeros((height, width), np.uint8)
    notes = []

    def project(bounds, matrix):
        left, top, right, bottom = bounds
        points = np.float32([[left, top], [right, top], [right, bottom], [left, bottom]])
        return cv2.perspectiveTransform(points[None], matrix)[0]

    for index in reversed(range(len(cards))):
        matrix = cv2.getPerspectiveTransform(UNIT_QUAD, content_quads[index])
        covered = hidden.copy()
        for bounds in occlusions[index]:
            cv2.fillConvexPoly(covered, project(bounds, matrix).astype(np.int32), 255)
        sections = {}
        for name, bounds in TEMPLATE_SECTIONS.items():
            quad = project(bounds, matrix)
            section_mask = np.zeros_like(hidden)
            cv2.fillConvexPoly(section_mask, quad.astype(np.int32), 255)
            visible = np.count_nonzero((section_mask != 0) & (covered == 0))
            sections[name] = {"quad": quad.tolist(), "visible_fraction": min(1., visible / max(1., cv2.contourArea(quad)))}
        notes.append({"printing": cards[index][0], "name": cards[index][1], "quad": sleeve_quads[index].tolist(),
                      "content_quad": content_quads[index].tolist(), "sections": sections})
        cv2.fillConvexPoly(hidden, sleeve_quads[index].astype(np.int32), 255)
    return list(reversed(notes))


def render_trial_frame(records, seed, mode, artifact=None):
    rng = np.random.default_rng(seed)
    cards = []
    occlusions = []
    chosen = rng.choice(len(records), min(len(records), 4), replace=False)
    for index in chosen:
        printing, name, _, _, path = records[index]
        if artifact is not None:
            occlusions.append([])
        with Image.open(path) as image:
            cards.append((printing, name, appearance(image.convert("RGB"), rng, mode,
                                                       occlusions[-1] if artifact is not None else None)))
    level = seed % 3
    sleeve = (22, 23, 27) if seed % 2 else (220, 225, 225)
    content_quads = [] if artifact is not None else None
    board, quads, square, _ = render_board(cards, seed, level, card_width=WIDTHS[level], sleeve=sleeve, clutter=True,
                                         content_quads=content_quads)
    board = camera_texture(board, quads, rng, mode)
    if artifact is not None:
        artifact["image"] = board
        artifact["cards"] = annotated_regions(board, cards, quads, content_quads, occlusions)
    return Image.fromarray(board), cards, quads, square, rng


def make_scene(records, references, seed, mode, artifact=None, add_rotated=False):
    frame, cards, quads, square, rng = render_trial_frame(records, seed, mode, artifact)
    board = np.asarray(frame)
    truth = visible_boxes(quads, frame.size, with_indices=True)
    started = perf_counter()
    proposals = [proposal for proposal in detect_cards(frame) if proposal["detected"]]
    standard_ms = (perf_counter() - started) * 1000
    standard_count = len(proposals)
    if add_rotated:
        proposals += rotated_proposals(frame, proposals)
    detector_ms = (perf_counter() - started) * 1000
    pairs = assigned(truth, list(enumerate(proposals)), lambda a, b: iou(a[1], b[1]["bbox"]), IOU)
    labels = {j: cards[i][1] for (i, _), (j, _) in pairs}
    oracles = []
    for i, _ in truth:
        quad = (quads[i] + rng.uniform(-2.5, 2.5, (4, 2))).astype(np.float32)
        aligned = cv2.warpPerspective(board, cv2.getPerspectiveTransform(quad, square), (160, 224))
        oracles.append((cards[i][1], ranked(Image.fromarray(aligned), references)))
    def make_proposal(j, proposal):
        overlap, closest = max(((iou(box, proposal["bbox"]), i) for i, box in truth), default=(0., None))
        can_match = j in labels or add_rotated and overlap > IOU
        candidates = ranked(proposal["image"], references) if can_match else []
        best_name = candidates[0][0] if candidates else None
        recognizable = closest is not None and best_name == cards[closest][1]
        quality = .85 * overlap + .15 * float(recognizable and overlap > IOU)
        return {"box": proposal["bbox"], "features": features(proposal), "label": labels.get(j),
                "quality": quality, "candidates": candidates}

    return {"truth": truth, "oracles": oracles, "standard_count": standard_count,
            "truth_names": {i: cards[i][1] for i, _ in truth},
            "standard_ms": standard_ms, "detector_ms": detector_ms,
            "proposals": [make_proposal(j, proposal) for j, proposal in enumerate(proposals)]}


def scenes(records, references, count, seed, mode, add_rotated=False):
    return [make_scene(records, references, seed + i,
                       PROFILES[i % len(PROFILES)] if mode == "mix-all" else mode,
                       add_rotated=add_rotated) for i in range(count)]


def frozen_scenes(records, cache, seed, use_sections, add_rotated):
    if cache is None:
        return scenes(records, gallery(records, use_sections), 12, seed, "mix-all", add_rotated)
    signature = hashlib.sha256()
    for filename in ("joint_scanner_trial.py", "augment_art.py", "detect_cards.py",
                     "rotated_proposals.py", "train_board_detector.py", "art_match.py", "evaluate_boards.py"):
        signature.update(Path(__file__).with_name(filename).read_bytes())
    for printing, _, _, _, path in records:
        signature.update(f"{printing}:{path.stat().st_mtime_ns}".encode())
    signature.update(f"{seed}:{use_sections}:{add_rotated}".encode())
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / (signature.hexdigest()[:24] + ".json")
    if path.exists():
        result = json.loads(path.read_text(encoding="utf8"))
        for scene in result:
            scene["truth_names"] = {int(index): name for index, name in scene["truth_names"].items()}
        return result
    result = scenes(records, gallery(records, use_sections), 12, seed, "mix-all", add_rotated)
    temporary = path.with_suffix(".part")
    temporary.write_text(json.dumps(result, default=lambda value: value.tolist(), separators=(",", ":")),
                         encoding="utf8")
    temporary.replace(path)
    return result


def fit(train, box_quality=False):
    proposals = [item for scene in train for item in scene["proposals"]]
    parameters = dict(n_estimators=28, max_depth=12, min_samples_leaf=2, random_state=6409, n_jobs=1)
    if box_quality:
        detector = ExtraTreesRegressor(**parameters)
        target = [item["quality"] for item in proposals]
        weights = [1 + 2 * label for label in target]
        detector.fit([item["features"] for item in proposals], target, sample_weight=weights)
    else:
        detector = ExtraTreesClassifier(class_weight="balanced", **parameters)
        detector.fit([item["features"] for item in proposals], [item["label"] is not None for item in proposals])
    data = []
    for scene in train:
        for name, candidates in scene["oracles"]:
            data.extend(fit_id_rows(candidates, name))
        for item in scene["proposals"]:
            if item["label"]:
                data.extend(fit_id_rows(item["candidates"], item["label"]))
    x, y = zip(*data)
    identification = LogisticRegression(class_weight="balanced", random_state=6409).fit(x, y)
    return detector, identification


def counts(data, detector=None, identification=None, *, rematch=False, standard_only=False, threshold=.5):
    result = dict(visible=0, detected=0, false_boxes=0, oracle_top1=0, oracle_top5=0,
                  pipeline_top1=0, pipeline_top5=0)

    def best(candidates):
        if identification is None:
            return list(dict.fromkeys(name for name, _ in candidates))[:5]
        ranked_names, vectors = zip(*candidates)
        probability = identification.predict_proba(np.array(vectors))[:, 1]
        return list(dict.fromkeys(ranked_names[i] for i in np.argsort(-probability, kind="stable")))[:5]

    for scene in data:
        result["visible"] += len(scene["truth"])
        for label, candidates in scene["oracles"]:
            outcome = best(candidates)
            result["oracle_top1"] += outcome[:1] == [label]
            result["oracle_top5"] += label in outcome
        selected = scene["proposals"][:scene["standard_count"]] if standard_only else scene["proposals"]
        if detector is not None and selected:
            values = [item["features"] for item in selected]
            probabilities = (detector.predict_proba(values)[:, 1] if hasattr(detector, "predict_proba")
                             else detector.predict(values))
            selected = [item for item, probability in zip(selected, probabilities) if probability >= threshold]
        matches = {}
        if rematch:
            pairs = assigned(scene["truth"], list(enumerate(selected)), lambda a, b: iou(a[1], b[1]["box"]), IOU)
            matches = {j: scene["truth_names"][i] for (i, _), (j, _) in pairs}
        for index, proposal in enumerate(selected):
            label = matches.get(index) if rematch else proposal["label"]
            result["detected"] += label is not None
            result["false_boxes"] += label is None
            if label:
                outcome = best(proposal["candidates"])
                result["pipeline_top1"] += outcome[:1] == [label]
                result["pipeline_top5"] += label in outcome
    return result


def select_threshold(data, detector, identity, baseline):
    candidates = [(cutoff, counts(data, detector, identity, rematch=True, threshold=cutoff))
                  for cutoff in (.15, .25, .35, .5, .65, .8)]
    eligible = [(threshold, row) for threshold, row in candidates
                if row["detected"] >= baseline["detected"] and row["false_boxes"] <= baseline["false_boxes"]]
    return max(eligible or candidates,
               key=lambda candidate: (candidate[1]["pipeline_top1"], candidate[1]["pipeline_top5"],
                                      -candidate[1]["false_boxes"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--train-seed", type=int, default=97631)
    parser.add_argument("--train-scenes", type=int, default=24)
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--evaluation-seed", type=int, help="Separate challenge seed. Leave unset for the frozen split.")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--export-training-scenes", type=Path, help="Export labeled JPEGs and metadata into .cache.")
    parser.add_argument("--sections", action="store_true", help="Train identity ranking with section similarities.")
    parser.add_argument("--rotated-proposals", action="store_true", help="Try rotated and small contour proposals offline.")
    parser.add_argument("--box-quality", action="store_true", help="Fit continuous crop overlap and recognition quality.")
    parser.add_argument("--threshold", type=float, help="Frozen threshold selected on development data.")
    parser.add_argument("--public-manifest", type=Path, help="Frozen list of local public references for training only.")
    parser.add_argument("--evaluation-cache", type=Path, help="Cache fixed scenes and proposal features for this run.")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("This evaluation is already frozen")
    cv2.setNumThreads(1)
    parts = split_prints()
    training = expanded_training(parts, args.public_manifest)
    if args.export_training_scenes:
        output = args.export_training_scenes.resolve()
        if not output.is_relative_to((ROOT / ".cache").resolve()):
            parser.error("Exported photos must stay inside .cache")
        output.mkdir(parents=True, exist_ok=True)
        references = gallery(training, args.sections)
        train = []
        for i in range(args.train_scenes):
            seed = args.train_seed + i
            artifact = {}
            train.append(make_scene(training, references, seed, args.profile, artifact, args.rotated_proposals))
            image = artifact["image"]
            name = f"board-{seed}"
            if not cv2.imwrite(str(output / f"{name}.jpg"), cv2.cvtColor(image, cv2.COLOR_RGB2BGR)):
                raise OSError(f"Could not save board {seed}")
            labels = {"seed": seed, "profile": args.profile, "size": [image.shape[1], image.shape[0]],
                      "section_geometry": "Approximate template regions projected through known geometry",
                      "cards": artifact["cards"]}
            (output / f"{name}.json").write_text(json.dumps(labels, indent=2) + "\n", encoding="utf8")
    else:
        train = scenes(training, gallery(training, args.sections), args.train_scenes, args.train_seed,
                       args.profile, args.rotated_proposals)
    detector, identity = fit(train, args.box_quality)
    final_seed = args.evaluation_seed if args.evaluation_seed is not None else (
        DEV_SEED if args.split == "dev" else TEST_SEED)
    held = frozen_scenes(parts[args.split], args.evaluation_cache, final_seed, args.sections, args.rotated_proposals)
    baseline = counts(held, rematch=args.rotated_proposals, standard_only=True)
    threshold = args.threshold if args.threshold is not None else .5
    if args.rotated_proposals and args.split == "dev" and args.threshold is None:
        threshold, trained = select_threshold(held, detector, identity, baseline)
    else:
        trained = counts(held, detector, identity, rematch=args.rotated_proposals, threshold=threshold)
    report = {
        "profile": args.profile, "train_scenes": args.train_scenes, "train_seed": args.train_seed,
        "split": args.split, "evaluation_scenes": len(held), "evaluation_seed": final_seed, "sections": args.sections,
        "rotated_proposals": args.rotated_proposals,
        "box_quality": args.box_quality,
        "training_prints": len(training),
        "public_training_prints": len(training) - len(parts["train"]),
        "detector_threshold": threshold,
        "proposal_ms_median": {key: float(np.median([scene[key] for scene in held]))
                               for key in ("standard_ms", "detector_ms")},
        "baseline": baseline,
        "proposal_union": counts(held, rematch=True) if args.rotated_proposals else None,
        "trained": trained,
        "identity_coefficients": identity.coef_[0].tolist(),
        "scope": "Simulated boards. Clean reference art for each evaluation name is in that split's gallery. "
                 "Detector is a Python proposal verifier, independent of the production browser detector.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
