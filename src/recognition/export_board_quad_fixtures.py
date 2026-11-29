"""Export the fixed development, test and clarification fixtures with their labels."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2

from board_quad_scenes import PROFILES, SPLIT_SEEDS, art_manifest, render, split_art, supplement_art


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_fixtures(source, output, extra):
    parts = split_art(source, extra)
    output.mkdir(parents=True, exist_ok=True)
    rows, pairs = [], []

    def save(split, scene, seed, profile, view="overview"):
        size = (960, 720)
        frame, labels = render(parts[split], seed, profile, size, export=True, view=view)
        path = output / f"{scene}-{view.replace(' ', '-')}.jpg"
        if not cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 96]):
            raise OSError(f"Could not save {path}")
        row = {"id": path.stem, "session": scene, "profile": profile, "split": split,
               "file": path.name, "size": list(size), "sha256": digest(path), "labels": labels, "ignore": []}
        return row

    for split, count in (("dev", 7), ("test", 14)):
        for i in range(count):
            rows.append(save(split, f"{split}-{i:02d}", SPLIT_SEEDS[split] + i, PROFILES[i % len(PROFILES)]))
    for i, profile in enumerate(("overhead", "attachments", "dark sleeves")):
        scene = f"pair-{i:02d}"
        seed = SPLIT_SEEDS["test"] + 500 + i
        overview = save("test", scene, seed, profile, "paired overview")
        closeup = save("test", scene, seed, profile, "reveal")
        overview["split"] = closeup["split"] = "paired"
        pairs.append({"session": scene, "overview": overview, "closeup": closeup})
    manifest = {"definition": "Frozen procedural boards with cached Scryfall artwork",
                "seeds": SPLIT_SEEDS, "boards": rows, "pairs": pairs, "art": art_manifest(parts, source)}
    path = output / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--extra-art", type=Path)
    parser.add_argument("--fetch-extra-art", action="store_true")
    args = parser.parse_args()
    source = args.source.resolve()
    extra = args.extra_art.resolve() if args.extra_art else None
    if args.fetch_extra_art:
        if extra is None:
            parser.error("--fetch-extra-art requires --extra-art")
        supplement_art(source, extra)
    cv2.setNumThreads(1)
    manifest = export_fixtures(source, args.out.resolve(), extra)
    print(f"{manifest} SHA-256 {digest(manifest)}", flush=True)


if __name__ == "__main__":
    main()
