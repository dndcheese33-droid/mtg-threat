"""Build browser CNNscan and Partscan reference indexes from local labeled prints."""

import base64
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

from art_match import INDEX, ROOT


REGIONS = ((4, 3, 24, 5), (5, 9, 22, 9), (5, 18, 22, 9), (5, 29, 22, 10))
OUTPUT = ROOT / "web/data"
MODEL = ROOT / ".cache/squeezenet-1.1-7.onnx"


def encode(vector):
    return base64.b64encode(np.round(np.clip(vector, -1, 1) * 127).astype(np.int8)).decode("ascii")


def unit(vector, center=False):
    if center:
        vector = vector - vector.mean()
    return vector / max(float(np.linalg.norm(vector)), 1e-8)


def cnn(card, session):
    size = card.size
    box = tuple(round(dimension * fraction) for dimension, fraction in zip(
        (*size, *size), (.10, 32 / 224, .90, 116 / 224), strict=True))
    pixels = np.asarray(card.crop(box).resize((224, 224), Image.Resampling.BILINEAR), dtype=np.float32) / 255
    normalized = ((pixels - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225]))
    return unit(session.run(None, {"data": normalized.transpose(2, 0, 1)[None]})[0].ravel())


def parts(card):
    pixels = np.asarray(card.resize((32, 44), Image.Resampling.BILINEAR).convert("L"), dtype=np.float32)
    vectors = []
    for x, y, w, h in REGIONS:
        xx = [x + int((i + .5) * w / 8) for i in range(8)]
        yy = [y + int((i + .5) * h / 4) for i in range(4)]
        vectors.append(unit(pixels[np.ix_(yy, xx)].ravel(), center=True))
    return np.concatenate(vectors)


def references():
    paths = {path.stem: path for folder in ("data/card-images", ".cache/rl_filters/normals")
             for path in (ROOT / folder).glob("*.jpg")}
    names = {}
    with INDEX.open(encoding="utf-8") as stream:
        for line in stream:
            printing, name, _ = json.loads(line)
            names[printing] = name
    # Local seed hashes also cover alternate printings of already indexed artwork.
    for row in json.loads((ROOT / "src/recognition/card_hashes.json").read_text(encoding="utf-8")):
        names.setdefault(row["scryfall_id"], row["name"])
    candidate_file = ROOT / ".cache/rl_filters/candidates.json"
    if candidate_file.exists():
        for name, rows in json.loads(candidate_file.read_text(encoding="utf-8")).items():
            for row in rows:
                names.setdefault(row["id"], name)
    return [(printing, names[printing], paths[printing]) for printing in sorted(paths.keys() & names.keys())]


def main():
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(MODEL), sess_options=opts, providers=["CPUExecutionProvider"])
    outputs = {"cnnscan": [], "partscan": []}
    for printing, name, path in references():
        with Image.open(path) as source:
            card = source.convert("RGB")
        outputs["cnnscan"].append([name, printing, encode(cnn(card, session))])
        outputs["partscan"].append([name, printing, encode(parts(card))])
    for mode, rows in outputs.items():
        if not rows:
            raise ValueError("No labeled reference images are available")
        path = OUTPUT / f"{mode}.js"
        path.write_text(f"window.MTG_{mode.upper()} = " + json.dumps(rows, ensure_ascii=True,
                        separators=(",", ":")) + ";\n", encoding="utf-8")
        print(mode, len(rows), "printings,", len({row[0] for row in rows}), "names,", path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
