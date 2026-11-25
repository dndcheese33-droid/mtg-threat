import sys
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from live_scan import find_card_boxes  # noqa: E402


def test_sleeve_fallback_separates_cards_on_colored_mat():
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    frame[:] = (55, 45, 180)
    expected = []
    for x in (45, 190, 335, 480):
        y, width, height = 165, 76, 112
        cv2.rectangle(frame, (x, y), (x + width, y + height), (235, 235, 235), -1)
        cv2.rectangle(frame, (x + 5, y + 5), (x + width - 5, y + height - 5), (50, 65, 75), -1)
        expected.append((x, y, width + 1, height + 1))

    boxes = find_card_boxes(frame, cv2)

    assert len(boxes) == 4
    for x, y, width, height in expected:
        assert any(
            abs(bx - x) <= 3 and abs(by - y) <= 3
            and abs(bw - width) <= 5 and abs(bh - height) <= 5
            for bx, by, bw, bh in boxes
        )
