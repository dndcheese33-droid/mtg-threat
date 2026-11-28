"""Refine the saved NexiGo detector warps against clean Scryfall normals."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import subprocess
import sys
from urllib.request import urlopen

import cv2
import numpy as np

from art_match import ROOT


CROPS = ROOT / ".cache/live_scan/warped"
WORK = ROOT / ".cache/rl_filters"
NAMES = {
    "bottom-land": "Mountain",
    "row2-fourth": "Maskwood Nexus",
    "row2-left": "Peter Parker's Camera",
    "row2-middle": "Clock of Omens",
    "row2-right": "High-Speed Hoverbike",
    "row2-second": "Firdoch Core",
    "stack-front": "Cavern of Souls",
    "top-left": "Magda, Brazen Outlaw",
    "top-middle": "Metallic Mimic",
    "top-right": "Roaming Throne",
}
SIZE = (140, 195)
MIN_ECC = .70


def candidates():
    by_name = {name: [] for name in NAMES.values()}
    with gzip.open(ROOT / "data/unique-artwork.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            name = row["name"]
            normal = row.get("image_uris", {}).get("normal")
            if name in by_name and normal and (name != "Mountain" or row["set"] == "bfz"):
                by_name[name].append({"id": row["id"], "set": row["set"], "number": row["collector_number"],
                                      "normal": normal})
    return by_name


def read_normal(row):
    path = WORK / "normals" / (row["id"] + ".jpg")
    try:
        if not path.exists():
            with urlopen(row["normal"], timeout=8) as response:
                data = response.read(2_000_000)
            path.write_bytes(data)
        return cv2.imread(str(path))
    except OSError:
        return None


def gray(image):
    return cv2.GaussianBlur(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (5, 5), 1)


def align(photo, normal):
    reference = cv2.resize(normal, SIZE, interpolation=cv2.INTER_AREA)
    height, width = photo.shape[:2]
    mask = np.zeros((height, width), np.uint8)
    mask[9:-9, 7:-7] = 255
    # Keep the warp close to the detector geometry. Reflections and low contrast
    # can otherwise let ECC converge to a small unrelated patch.
    try:
        score, matrix = cv2.findTransformECC(
            gray(photo), gray(reference), np.eye(2, 3, dtype=np.float32),
            cv2.MOTION_AFFINE, (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 80, 1e-5),
            mask, 5,
        )
    except cv2.error:
        return None
    corners = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    moved = cv2.transform(corners[None], matrix)[0]
    displacement = float(np.max(np.linalg.norm((moved - corners) / [width, height], axis=1)))
    warped = cv2.warpAffine(reference, matrix, SIZE, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    valid = cv2.warpAffine(np.full_like(mask, 255), matrix, SIZE,
                           flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP)
    valid &= mask
    a, b = gray(photo)[valid > 0], gray(warped)[valid > 0]
    if len(a) < .65 * width * height or min(a.std(), b.std()) < 5:
        return None
    correlation = float(np.corrcoef(a, b)[0, 1])
    return correlation, displacement, warped, valid, float(score)


def run_crop(key):
    cv2.setNumThreads(1)
    name = NAMES[key]
    photo = cv2.imread(str(CROPS / f"{key}.png"))
    if photo is None:
        return {"name": name, "status": "missing crop"}
    photo = cv2.resize(photo, SIZE, interpolation=cv2.INTER_AREA)
    ranked = []
    rows = json.loads((WORK / "candidates.json").read_text(encoding="utf-8"))[name]
    with ThreadPoolExecutor(max_workers=4) as executor:
        for row, normal in zip(rows, executor.map(read_normal, rows)):
            if normal is not None and (result := align(photo, normal)) is not None:
                ranked.append((row, result))
    ranked.sort(key=lambda item: item[1][0], reverse=True)
    plausible = [item for item in ranked if item[1][1] <= .15]
    if not plausible:
        return {"name": name, "status": "no plausible warp", "candidates": len(rows),
                "best_unconstrained_correlation": round(ranked[0][1][0], 5) if ranked else None}
    row, (correlation, displacement, warped, valid, ecc) = plausible[0]
    accepted = correlation >= MIN_ECC
    if accepted:
        np.savez_compressed(WORK / f"{key}.npz", reference=warped, photo=photo, valid=valid)
    return {"name": name, "status": "accepted" if accepted else "poor alignment", **row,
            "correlation": round(correlation, 5), "ecc": round(ecc, 5),
            "corner_displacement": round(displacement, 5), "candidates": len(rows),
            "runner_up_correlation": round(plausible[1][1][0], 5) if len(plausible) > 1 else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crop", choices=NAMES)
    args = parser.parse_args()
    if args.crop:
        print(json.dumps(run_crop(args.crop)))
        return
    (WORK / "normals").mkdir(parents=True, exist_ok=True)
    (WORK / "candidates.json").write_text(json.dumps(candidates()), encoding="utf-8")
    results = {}
    for key, name in NAMES.items():
        try:
            completed = subprocess.run([sys.executable, __file__, "--crop", key], timeout=60,
                                       capture_output=True, text=True, check=True, encoding="utf-8")
            results[key] = json.loads(completed.stdout)
        except subprocess.TimeoutExpired:
            results[key] = {"name": name, "status": "timeout after 60 seconds"}
        except subprocess.CalledProcessError as error:
            results[key] = {"name": name, "status": "failed", "error": error.stderr.strip()}
        print(key, results[key]["status"], results[key].get("correlation"), flush=True)
    output = ROOT / "results/rl_filters"
    output.mkdir(parents=True, exist_ok=True)
    (output / "alignment.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
