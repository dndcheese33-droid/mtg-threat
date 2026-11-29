"""Regression checks for local image eligibility and leakage-resistant splits."""

import gzip
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/recognition"))

from board_quad_scenes import order_key
from prepare_corner_artwork import inventory, records, training_manifest


def print_record(identifier, artwork, border="black", *, legal="legal", games=("paper",)):
    return {"id": identifier, "name": identifier.title(), "type_line": "Land",
            "illustration_id": artwork, "border_color": border,
            "legalities": {"commander": legal}, "games": list(games)}


def write_lines(path, items):
    path.write_text("".join(json.dumps(item) + "\n" for item in items), encoding="utf-8")


def artwork_for_split(split):
    for i in range(1000):
        artwork = f"illustration-{i}"
        bucket = int.from_bytes(order_key(artwork)[:4], "big") % 100
        if (0 <= bucket < 15 and split == "test" or 15 <= bucket < 30 and split == "dev"
                or bucket >= 30 and split == "train"):
            return artwork
    raise AssertionError(f"No artwork for split {split}")


def test_streams_gzip_by_magic_and_json_array_across_read_blocks(tmp_path):
    entries = [{"id": "start"}, {"id": "long", "field": "x" * 80000}, {"id": "last"}]
    array = tmp_path / "import.json"
    array.write_text("\n  " + json.dumps(entries), encoding="utf-8-sig")
    assert list(records(array)) == entries

    packed = tmp_path / "catalog.unknown"
    with gzip.open(packed, "wt", encoding="utf-8") as stream:
        for entry in entries:
            stream.write(json.dumps(entry) + "\n")
    assert list(records(packed)) == entries

    array.write_text('[{"id": "start"}, {"truncated"', encoding="utf-8")
    with pytest.raises(ValueError, match="Truncated JSON array"):
        list(records(array))


def test_groups_border_variants_and_identical_image_bytes_across_artwork_ids(tmp_path):
    train = artwork_for_split("train")
    validation = artwork_for_split("dev")
    metadata = tmp_path / "prints.jsonl"
    write_lines(metadata, [
        print_record("print-a", train),
        print_record("print-b", train, "white"),
        print_record("print-c", validation),
        print_record("print-forbidden", "banned", legal="banned"),
        print_record("print-online", "digital", games=("arena",)),
        print_record("print-unavailable", "missing"),
    ])
    for identifier, image in (("print-a", b"same"), ("print-b", b"white"), ("print-c", b"same"),
                              ("print-forbidden", b"banned"), ("print-online", b"digital")):
        (tmp_path / f"{identifier}.jpg").write_bytes(image)

    result = inventory([metadata], [tmp_path])
    assert result["catalogue_illustrations"] == result["catalogue_with_black_border"] == 3
    split_with_variants, = [part for part in result["splits"].values() if part]
    assert {item["id"] for item in split_with_variants} == {"print-a", "print-b", "print-c"}


def test_border_training_policy_keeps_evaluation_fixed_and_checks_asset_hashes(tmp_path):
    metadata = tmp_path / "prints.jsonl"
    entries = []
    for split in ("train", "dev", "test"):
        for border in ("black", "white"):
            identifier = f"{split}-{border}"
            entries.append(print_record(identifier, artwork_for_split(split), border))
            (tmp_path / f"{identifier}.jpg").write_bytes(identifier.encode())
    write_lines(metadata, entries)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(inventory([metadata], [tmp_path])), encoding="utf-8")

    mixed = training_manifest(manifest, "mixed")
    black = training_manifest(manifest, "black")
    assert {item.border for item in mixed["train"]} == {"black", "other"}
    assert [item.id for item in black["train"]] == ["train-black"]
    assert black["dev"] == mixed["dev"]
    assert black["test"] == mixed["test"]

    (tmp_path / "dev-black.jpg").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Imported artwork changed"):
        training_manifest(manifest, "black")
