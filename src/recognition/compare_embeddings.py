"""Compare an optional pretrained image embedding against hashes on resized dev prints."""
import argparse
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
import onnxruntime as ort

from art_match import LOCAL, ROOT, image_matches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ROOT / ".cache/squeezenet-1.1-7.onnx")
    args = parser.parse_args()
    model = args.model.resolve()
    model.relative_to(ROOT)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    session = ort.InferenceSession(str(model), sess_options=opts, providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name
    mean = np.array([.485, .456, .406], np.float32)
    std = np.array([.229, .224, .225], np.float32)
    rows = json.loads(LOCAL.read_text(encoding="utf-8"))
    groups = {}
    for row in sorted(rows):
        groups.setdefault(row[1], []).append(row)
    groups = {name: rows for name, rows in groups.items() if len(rows) >= 7}
    targets = sorted(groups)[:12]
    allowed = {row[0] for name in targets for row in groups[name][3:7]}
    denied = {row[0] for row in rows if row[0] not in allowed}

    def image(id_):
        with Image.open(ROOT / "data/card-images" / f"{id_}.jpg") as source:
            return source.convert("RGB")

    def vector(card):
        pixels = np.array(card.resize((160, 224), Image.Resampling.BILINEAR).crop((16,32,144,116)).resize((224,224)), dtype=np.float32)
        tensor = ((pixels / 255 - mean) / std).transpose(2, 0, 1)[None]
        result = session.run(None, {input_name: tensor})[0].ravel()
        return result / max(1e-12, np.linalg.norm(result))

    names, vectors = zip(*((name, vector(image(id_))) for name in targets for id_, _, _ in groups[name][3:7]))
    refs = np.asarray(vectors)
    results = dict(hash_top1=0, hash_top5=0, embedding_top1=0, embedding_top5=0, count=len(targets), hash_ms=0, embedding_ms=0)
    for name in targets:
        card = image(groups[name][2][0])
        card.thumbnail((80,112), Image.Resampling.LANCZOS)
        t = time.perf_counter()
        hashes = [key for key, _ in image_matches([card], names=targets, exclude=denied, seed_only=True)[:5]]
        results["hash_ms"] += 1000 * (time.perf_counter() - t)
        t = time.perf_counter()
        similarity = refs @ vector(card)
        embeddings = list(dict.fromkeys(names[i] for i in np.argsort(-similarity)))[:5]
        results["embedding_ms"] += 1000 * (time.perf_counter() - t)
        for label, ranking in (("hash", hashes), ("embedding", embeddings)):
            results[label+"_top1"] += ranking[0] == name
            results[label+"_top5"] += name in ranking
    for key in ("hash_ms", "embedding_ms"):
        results[key] = round(results[key] / len(targets), 3)
    print(json.dumps(results))
    (ROOT / "results/squeezenet-art-dev.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
