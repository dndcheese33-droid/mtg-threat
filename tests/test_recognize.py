import sys
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "recognition"))
import recognize  # noqa: E402


def test_prewarped_crop_skips_redundant_perspective_ocr(monkeypatch):
    image = Image.new("RGB", (170, 240), "white")
    perspective_view = Image.new("RGB", (600, 840), "white")
    ocr_inputs = []
    monkeypatch.setattr(recognize, "_card_views", lambda _image: [perspective_view])
    monkeypatch.setattr(
        recognize,
        "_read_title",
        lambda current: (ocr_inputs.append(current) or ("Sol Ring", 0.99)),
    )

    result = recognize.identify_image(
        image,
        candidate_names=["Sol Ring"],
        database_entries=[{"name": "Sol Ring", "hash": "0", "title_hash": "0"}],
        query_hashes=[{"hash": "0", "title_hash": "0"}],
        prewarped=True,
    )

    assert result["name"] == "Sol Ring"
    assert ocr_inputs == [image]
