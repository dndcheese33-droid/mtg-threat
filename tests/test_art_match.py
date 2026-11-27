import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))

import recognize
from art_match import descriptor
from evaluate_boards import assigned


def test_art_primary_and_abstention(monkeypatch):
    image = Image.new("RGB", (160, 224))
    assert len(descriptor(image)) == 52
    monkeypatch.setattr(recognize, "_read_title", lambda _: ("", 0))
    monkeypatch.setattr(recognize, "image_matches", lambda *args, **kwargs: [("Sol Ring", .91), ("Arcane Signet", .75)])
    assert recognize.rank_image(image)["name"] == "Sol Ring"
    monkeypatch.setattr(recognize, "image_matches", lambda *args, **kwargs: [("Sol Ring", .81), ("Arcane Signet", .80)])
    result = recognize.rank_image(image)
    assert result["name"] == ""
    assert [entry["name"] for entry in result["candidates"]] == ["Sol Ring", "Arcane Signet"]


def test_duplicate_labels_require_distinct_detections():
    assert len(assigned(["Sol Ring", "Sol Ring"], [["Sol Ring"]], lambda a, b: a in b)) == 1


def test_artwork_shard_manifest_and_vectors():
    import json

    root = ROOT / "web/data/art"
    manifest = (root / "manifest.js").read_text(encoding="utf-8").strip()
    names = json.loads(manifest.removeprefix("window.MTG_ART_SHARDS=").removesuffix(";"))
    assert names
    for name in names:
        shard = root / name
        assert shard.stat().st_size < 20_000_000
        payload = shard.read_text(encoding="utf-8").strip()
        rows = json.loads(payload.removeprefix("window.MTG_ART_ROWS.push(...").removesuffix(");"))
        assert rows and all(card and len(bytes.fromhex(vector)) == 52 for card, vector, *_ in rows)


def test_frozen_synthetic_fixtures_exclude_all_query_prints():
    import json

    cases = json.loads((ROOT / "tests/synthetic_board_split.json").read_text(encoding="utf-8"))
    dev = dict(cases["dev"])
    final = dict(cases["final"])
    assert len(dev) == len(final) == 12
    assert set(dev).isdisjoint(final)
    assert set(dev.values()).isdisjoint(final.values())
    assert (set(dev) | set(final)) <= set(cases["exclude_reference_ids"])



def test_multiple_card_augmentation_keeps_each_label():
    from augment_art import TAGS, train_batch

    images = [("a", "Sol Ring", Image.effect_noise((160, 224), 35).convert("RGB")),
              ("b", "Command Tower", Image.new("RGB", (160, 224), "blue")),
              ("c", "Island", Image.new("RGB", (160, 224), "red"))]
    rows = list(train_batch(images))
    assert len(rows) == 12
    for _, name, _ in images:
        matches = {id_.split(":")[-1]: value for id_, label, value in rows if label == name}
        assert set(matches) == set(TAGS)
        assert all(len(bytes.fromhex(value)) == 52 for value in matches.values())
        assert matches["clean"] != matches["extreme"]


def test_full_bleed_land_can_rescue_a_weak_art_match(monkeypatch):
    image = Image.new("RGB", (160, 224))
    monkeypatch.setattr(recognize, "_read_title", lambda _: ("", 0))

    def rank(*args, **options):
        if options.get("full_bleed"):
            return [("Mountain", .87), ("Forest", .74)]
        return [("Sol Ring", .73), ("Mountain", .71)]

    monkeypatch.setattr(recognize, "image_matches", rank)
    assert recognize.rank_image(image)["name"] == "Mountain"
    assert recognize.rank_image(image, exclude_prints=("held-out",))["name"] == ""
