"""Export an offline, browser-compatible local-feature pilot for replay."""

import base64
import json

import cv2

from benchmark_identity_remakes import local_features, read, reference_source, ROOT


def main():
    cv2.setNumThreads(1)
    orb = cv2.ORB_create(nfeatures=240, edgeThreshold=15, fastThreshold=9)
    split = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf8"))
    required = {printing for label in ("dev", "final") for printing, _ in split[label]}
    counts = {}
    rows = []
    for printing, name, path in reference_source(public=True):
        if printing not in required:
            if counts.get(name, 0) >= 4:
                continue
            counts[name] = counts.get(name, 0) + 1
        points, descriptors = local_features(orb, read(path))
        if descriptors is not None:
            rows.append([name, printing, points.round(2).tolist(),
                         base64.b64encode(descriptors).decode("ascii")])
    work = ROOT / ".cache/identity-remakes-v1"
    work.mkdir(parents=True, exist_ok=True)
    js = (ROOT / "tests/local_feature_trial.js").read_text(encoding="utf8")
    (work / "orb-browser.js").write_text(
        "window.localFeatureTrialGallery = " + json.dumps(rows, separators=(",", ":")) + ";\n" + js,
        encoding="utf8")
    print(f"Exported {len(rows)} reference printings for offline Edge replay.")


if __name__ == "__main__":
    main()
