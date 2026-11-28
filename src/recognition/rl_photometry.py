"""Offline, opt-in photometric simulations for the RL filter experiment."""

import argparse
import json
import subprocess
import sys

import cv2
import numpy as np
from sklearn.isotonic import IsotonicRegression

from align_rl_filters import WORK
from art_match import ROOT


OUTPUT = ROOT / "results/rl_filters"
KNOTS = np.linspace(0, 1, 16)
RL_FILTERS_ENABLED = False


def field_basis(shape):
    h, w = shape[:2]
    y, x = np.meshgrid(np.linspace(-1, 1, h), np.linspace(-1, 1, w), indexing="ij")
    return np.stack((x, y, x * y, x * x - np.mean(x * x), y * y - np.mean(y * y)), axis=-1)


def curves(image, knots, inverse=False):
    return np.stack([np.interp(image[..., i], knots[i] if inverse else KNOTS,
                               KNOTS if inverse else knots[i]) for i in range(3)], axis=-1)


def smooth(image, sigma):
    return cv2.GaussianBlur(image, (0, 0), sigma) if sigma else image


def measure(prediction, target, valid):
    prediction = np.clip(prediction, 0, 1)
    mu, nu = smooth(prediction, 1.5), smooth(target, 1.5)
    var = smooth(prediction ** 2, 1.5) - mu ** 2
    other_var = smooth(target ** 2, 1.5) - nu ** 2
    cov = smooth(prediction * target, 1.5) - mu * nu
    ssim = ((2 * mu * nu + .01 ** 2) * (2 * cov + .03 ** 2)
            / ((mu ** 2 + nu ** 2 + .01 ** 2) * (var + other_var + .03 ** 2)))
    return {"mse": round(float(np.mean((prediction[valid] - target[valid]) ** 2)), 7),
            "ssim": round(float(np.mean(ssim[valid])), 5)}


def jpeg(image, quality):
    _, encoded = cv2.imencode(".jpg", np.uint8(np.clip(image, 0, 1) * 255 + .5),
                              [cv2.IMWRITE_JPEG_QUALITY, quality])
    return cv2.imdecode(encoded, cv2.IMREAD_COLOR) / 255


def fit(source, target, mask):
    metrics = {"before": measure(source, target, mask)}
    # Estimate blur with a photometric nuisance regression so a dark exposure
    # does not by itself favor a wider kernel.
    def blur_error(sigma):
        values = smooth(source, sigma)[mask]
        design = np.column_stack((values, np.ones(len(values))))
        sampled = design[::4]
        coefficients = np.linalg.lstsq(sampled, target[mask][::4], rcond=None)[0]
        return np.mean((sampled @ coefficients - target[mask][::4]) ** 2)

    sigma = min((0, .5, .75, 1., 1.4, 1.8, 2.4, 3.2), key=blur_error)
    blurred = smooth(source, sigma)
    metrics["blur"] = measure(blurred, target, mask)
    x = blurred[mask][::3]
    y = target[mask][::3]
    matrix = np.linalg.solve(x.T @ x + 8 * np.eye(3), x.T @ y + 8 * np.eye(3))
    mixed = np.clip(blurred @ matrix, 0, 1)
    # Enforce a small minimum slope for a well-defined inverse.
    knots = np.array([IsotonicRegression(out_of_bounds="clip").fit(
        mixed[mask][::3, i], y[:, i]).predict(KNOTS) for i in range(3)])
    knots = .98 * knots + .02 * KNOTS
    tone = curves(mixed, knots)
    metrics["color_tone"] = measure(tone, target, mask)
    basis = field_basis(source.shape)
    design = basis[mask][::3]
    residual = (target - tone)[mask][::3]
    coefficients = np.linalg.solve(design.T @ design + 20 * np.eye(5), design.T @ residual)
    illuminated = tone + np.clip(basis @ coefficients, -.25, .25)
    metrics["illumination"] = measure(illuminated, target, mask)
    # Constrain this weakly identifiable component to an additive white veil.
    direction = 1 - illuminated[mask]
    veil = float(np.clip(np.sum(direction * (target - illuminated)[mask]) / np.sum(direction ** 2), 0, .20))
    hazed = np.clip((1 - veil) * illuminated + veil, 0, 1)
    metrics["haze"] = measure(hazed, target, mask)
    jpeg_choices = {quality: measure(jpeg(hazed, quality), target, mask) for quality in (55, 70, 85, 95, 100)}
    quality = min(jpeg_choices, key=lambda value: jpeg_choices[value]["mse"])
    metrics["jpeg_proxy"] = jpeg_choices[quality]
    residual = target - jpeg(hazed, quality)
    highpass = (residual - smooth(residual, 1.))[mask]
    noise = float(1.4826 * np.median(np.abs(highpass - np.median(highpass))))
    return {
        "channel_order": "BGR", "fit_size": [source.shape[1], source.shape[0]], "blur_sigma": sigma,
        "matrix": matrix.tolist(), "tone": knots.tolist(), "illumination": coefficients.tolist(),
        "veil": veil, "contrast_retention_after_veil": 1 - veil, "noise_sigma": noise,
        "jpeg_quality_proxy": quality, "metrics_in_sample": metrics,
        "summary": {
            "white_balance_relative": (matrix.sum(axis=0) / matrix.sum(axis=0).mean()).tolist(),
            "brightness_delta": float((tone - blurred)[mask].mean()),
            "contrast_ratio": float(tone[mask].std() / blurred[mask].std()),
            "saturation_ratio": float(np.ptp(tone[mask], axis=1).mean()
                                      / np.ptp(blurred[mask], axis=1).mean()),
        },
    }


def simulate(image, params, width, rng=None):
    h, w = image.shape[:2]
    sampled = cv2.resize(image, (width, round(width * h / w)), interpolation=cv2.INTER_AREA) / 255
    jitter = rng.uniform(.85, 1.15) if rng is not None else 1
    blurred = smooth(sampled, params["blur_sigma"] * jitter)
    tone = curves(np.clip(blurred @ params["matrix"], 0, 1), params["tone"])
    field = np.clip(field_basis(tone.shape) @ params["illumination"] * jitter, -.25, .25)
    veil = params["veil"] * jitter
    filtered = (1 - veil) * (tone + field) + veil
    if rng is not None:
        filtered += rng.normal(0, params["noise_sigma"] * jitter, filtered.shape)
    return np.uint8(jpeg(filtered, params["jpeg_quality_proxy"]) * 255 + .5)


def normalize(image, params):
    color = image / 255
    veil = params["veil"]
    field = np.clip(field_basis(color.shape) @ params["illumination"], -.25, .25)
    tone = np.clip((color - veil) / (1 - veil) - field, 0, 1)
    rgb = curves(tone, params["tone"], inverse=True) @ np.linalg.pinv(params["matrix"])
    return np.uint8(np.clip(rgb, 0, 1) * 255 + .5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    alignment = json.loads((OUTPUT / "alignment.json").read_text(encoding="utf-8"))
    if args.fit:
        with np.load(WORK / f"{args.fit}.npz") as data:
            valid = cv2.erode(data["valid"], np.ones((11, 11), np.uint8)) > 0
            params = fit(data["reference"] / 255, data["photo"] / 255, valid)
        print(json.dumps({"name": alignment[args.fit]["name"], **params}))
        return
    results = {}
    for key, row in alignment.items():
        if row["status"] != "accepted":
            continue
        try:
            completed = subprocess.run([sys.executable, __file__, "--fit", key], timeout=60,
                                       capture_output=True, text=True, encoding="utf-8", check=True)
            params = json.loads(completed.stdout)
            (OUTPUT / f"{key}.json").write_text(json.dumps(params, indent=2) + "\n", encoding="utf-8")
            results[key] = {"status": "fitted", **params["metrics_in_sample"]}
        except subprocess.TimeoutExpired:
            results[key] = {"status": "timeout after 60 seconds"}
        except subprocess.CalledProcessError as error:
            results[key] = {"status": "failed", "error": error.stderr.strip()}
        print(key, results[key]["status"], flush=True)
    (OUTPUT / "fit_summary.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
