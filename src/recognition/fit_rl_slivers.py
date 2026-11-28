"""Fit and replay the two exposed Mountain title bands from the NexiGo frame."""

import argparse
import json
import subprocess
import sys
from time import perf_counter

import cv2
import numpy as np

from rl_photometry import OUTPUT, ROOT, WORK, measure, smooth


def band(image, top, bottom):
    h, w = image.shape
    return image[round(h * top):round(h * bottom), round(w * .10):round(w * .90)]


def sliver(index):
    from rapidocr_onnxruntime import RapidOCR

    cv2.setNumThreads(1)
    paths = json.loads((WORK / "candidates.json").read_text(encoding="utf-8"))
    ref = next(row for row in paths["Mountain"] if row["number"] == "265")
    clean = cv2.imread(str(WORK / "normals" / (ref["id"] + ".jpg")), cv2.IMREAD_GRAYSCALE)
    real = cv2.imread(str(ROOT / f".cache/strip-1600-{index}.png"), cv2.IMREAD_GRAYSCALE)
    # Cached strips were enlarged; use the approximate width of their frame
    # quads. The two exposed title bands are independently cropped.
    target_band = band(real, .52 if index == 1 else .55, .85 if index == 1 else .86)
    target = cv2.resize(target_band, (140, 9), interpolation=cv2.INTER_AREA) / 255
    trials = []
    for top in (.055, .06, .065, .07):
        clean_band = band(clean, top, top + .055)
        source = cv2.resize(clean_band, (140, 9), interpolation=cv2.INTER_AREA) / 255
        for sigma in (0, .5, 1., 1.5, 2., 2.5):
            blurred = smooth(source, sigma)
            x = np.column_stack((blurred.ravel(), np.ones(blurred.size)))
            gain, offset = np.linalg.lstsq(x, target.ravel(), rcond=None)[0]
            gain = float(np.clip(gain, 0, 2))
            offset = float(np.mean(target - gain * blurred))
            predicted = np.clip(blurred * gain + offset, 0, 1)
            trials.append((float(np.mean((target - predicted) ** 2)), sigma, gain, offset, source, predicted))
    _, sigma, gain, offset, source, predicted = min(trials, key=lambda row: row[0])
    noise = float(np.std(target - predicted))
    rng = np.random.default_rng(2026 + index)
    simulated = np.clip(smooth(source, sigma * rng.uniform(.85, 1.15)) * gain + offset
                        + rng.normal(0, noise * rng.uniform(.85, 1.15), source.shape), 0, 1)
    ocr = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
    readings = {}
    for label, pixels in (("in_sample_real", target), ("unfiltered_reference", source), ("simulated", simulated)):
        image = cv2.resize(np.uint8(pixels * 255), (700, 45), interpolation=cv2.INTER_CUBIC)
        started = perf_counter()
        words, _ = ocr(cv2.cvtColor(image, cv2.COLOR_GRAY2BGR), use_det=False, use_cls=False)
        readings[label] = {"text": words[0][0] if words else "", "ms": round((perf_counter() - started) * 1000, 2)}
    valid = np.ones(target.shape, dtype=bool)
    return {"reference_name": "Mountain", "reference_id": ref["id"], "printing_verified": False,
            "width": 140, "height": 9, "blur_sigma": sigma, "contrast_gain": gain, "offset": offset,
            "residual_noise_sigma_proxy": noise, "in_sample_before": measure(source, target, valid),
            "in_sample_after": measure(predicted, target, valid), "ocr": readings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strip", type=int, choices=(1, 2))
    args = parser.parse_args()
    if args.strip:
        print(json.dumps(sliver(args.strip)))
        return
    for index in (1, 2):
        try:
            result = subprocess.run([sys.executable, __file__, "--strip", str(index)], timeout=60,
                                    capture_output=True, text=True, encoding="utf-8", check=True)
            report = json.loads(result.stdout)
        except subprocess.TimeoutExpired:
            report = {"status": "timeout after 60 seconds"}
        except subprocess.CalledProcessError as error:
            report = {"status": "failed", "error": error.stderr.strip()}
        (OUTPUT / f"title-sliver-{index}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(index, report.get("status", "fitted and evaluated"), flush=True)


if __name__ == "__main__":
    main()
