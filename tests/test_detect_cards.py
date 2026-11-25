import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "recognition"))
from detect_cards import detect_cards  # noqa: E402


def test_light_sleeve_fallback_finds_cards_on_colored_mat():
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    frame[:] = (180, 45, 55)
    expected = []
    for x in (45, 190, 335, 480):
        y, width, height = 165, 76, 112
        cv2.rectangle(frame, (x, y), (x + width, y + height), (235, 235, 235), -1)
        cv2.rectangle(frame, (x + 5, y + 5), (x + width - 5, y + height - 5), (50, 65, 75), -1)
        expected.append((x / 640, y / 480, (width + 1) / 640, (height + 1) / 480))

    regions = detect_cards(Image.fromarray(frame))

    assert len(regions) == 4
    for x, y, width, height in expected:
        assert any(
            abs(box[0] - x) <= 0.01 and abs(box[1] - y) <= 0.01
            and abs(box[2] - width) <= 0.01 and abs(box[3] - height) <= 0.01
            for box in (region["bbox"] for region in regions)
        )
