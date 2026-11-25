import sys
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "vision"))
from split_playmats import detect_regions  # noqa: E402


def test_saturated_playmat_fallback_finds_low_contrast_mat():
    image = np.full((480, 640, 3), (54, 54, 54), dtype=np.uint8)
    expected = np.array([[100, 20], [580, 40], [540, 450], [60, 430]])
    cv2.fillPoly(image, [expected], (0, 0, 180))

    regions = detect_regions(image, cv2, np)

    assert len(regions) == 1
    assert regions[0].shape == (4, 2)
    assert np.allclose(regions[0], expected, atol=8)
