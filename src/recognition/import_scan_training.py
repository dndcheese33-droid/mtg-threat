"""Import a reviewed scanner export into an ignored labeled fixture directory."""

import argparse
import base64
import binascii
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache"
MAX_EXPORT_BYTES = 100_000_000
LABELS = {"confirmed", "geometry-reviewed", "not-a-card"}


def point_ok(point):
    return (isinstance(point, list) and len(point) == 2
            and all(type(value) in (float, int) and math.isfinite(value) and -.05 <= value <= 1.05 for value in point))


def annotation(row, width, height):
    label = row.get("label")
    selection = row.get("selection") or {}
    quad = selection.get("quad")
    turns = row.get("quarterTurns")
    name = row.get("name")
    if (label not in LABELS or not isinstance(quad, list) or len(quad) != 4
            or not all(point_ok(point) for point in quad) or type(turns) is not int or not 0 <= turns < 4):
        raise ValueError("Invalid annotation, quadrilateral or rotation")
    if label == "confirmed" and (not isinstance(name, str) or not name.strip()):
        raise ValueError("Confirmed annotations need a card name")
    zone = row.get("zone")
    quantity = row.get("quantity")
    if zone not in {"battlefield", "graveyard"} or type(quantity) is not int or not 1 <= quantity <= 9999:
        raise ValueError("Invalid annotation zone or quantity")
    return {
        "label": label, "name": name if label == "confirmed" else None,
        "zone": zone, "quantity": quantity, "token_id": row.get("tokenId") if label == "confirmed" else None,
        "quad": quad, "pixel_quad": [[x * width, y * height] for x, y in quad],
        "partial": selection.get("partial"), "quarter_turns": turns,
        "geometry_reviewed": bool(row.get("geometryReviewed")),
        "initial": row.get("initial"),
    }


def load_frames(data):
    if data.get("version") != 1 or data.get("coordinateSpace") != "normalized image":
        raise ValueError("Expected an iTyrant version 1 training export")
    if not 1 <= len(data.get("frames", [])) <= 200:
        raise ValueError("The export must contain 1–200 labeled frames")
    for row in data["frames"]:
        prefix, separator, encoded = row["image"].partition(",")
        if not separator or prefix != "data:image/jpeg;base64":
            raise ValueError("Training frames must be JPEG data URLs")
        try:
            image = base64.b64decode(encoded, validate=True)
        except binascii.Error as error:
            raise ValueError("Invalid training image bytes") from error
        with Image.open(BytesIO(image)) as decoded:
            size = decoded.size
            if decoded.format != "JPEG" or max(size) > 8000 or size[0] * size[1] > 20_000_000:
                raise ValueError("Unsupported training frame dimensions or format")
            decoded.verify()
        annotations = [annotation(item, *size) for item in row["annotations"]]
        if not annotations:
            raise ValueError("Training frames need a reviewed annotation")
        yield image, {"width": size[0], "height": size[1],
                      "timestamp": row.get("timestamp"), "annotations": annotations}


def import_export(source, destination):
    root = destination.resolve()
    if not root.is_relative_to(CACHE.resolve()):
        raise ValueError("Write reviewed frames under the ignored .cache directory")
    if source.stat().st_size > MAX_EXPORT_BYTES:
        raise ValueError("Training export exceeds 100 MB")
    raw = source.read_bytes()
    session = hashlib.sha256(raw).hexdigest()[:16]
    output = root / session
    manifest_path = output / "labels.json"
    if manifest_path.is_file():
        return manifest_path

    data = json.loads(raw)
    if "summary" in data:
        data = data.get("training")
        if data is None:
            raise ValueError("The scan export contains no reviewed training frames")
    frames = list(load_frames(data))
    output.mkdir(parents=True, exist_ok=True)
    metadata = []
    for index, (image, notes) in enumerate(frames, 1):
        name = f"frame-{index:03d}.jpg"
        (output / name).write_bytes(image)
        metadata.append({"file": name, **notes})
    result = {"session": session, "split": "training", "frames": metadata}
    temporary = output / "labels.json.tmp"
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(manifest_path)
    return manifest_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--destination", type=Path, default=CACHE / "training-scan-imports")
    args = parser.parse_args()
    try:
        print(import_export(args.export, args.destination), flush=True)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
