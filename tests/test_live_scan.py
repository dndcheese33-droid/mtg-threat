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


def test_tracking_keeps_a_name_only_on_stable_overlaps():
    from live_scan import track_boxes

    tracks = track_boxes([], [(10, 20, 80, 110)])
    assert tracks[0]["stable"] == 1
    tracks[0]["name"] = "Sol Ring"
    tracks = track_boxes(tracks, [(12, 20, 80, 110)])
    assert tracks[0]["name"] == "Sol Ring" and tracks[0]["stable"] == 2
    tracks = track_boxes(tracks, [(130, 20, 80, 110)])
    assert tracks[0]["name"] == "" and tracks[0]["stable"] == 1


def test_replay_frame_and_overlays_without_a_camera(tmp_path):
    from live_scan import ReplayFrameSource, annotate_tracks

    image = np.zeros((90, 140, 3), dtype=np.uint8)
    fixture = tmp_path / "board.png"
    assert cv2.imwrite(str(fixture), image)
    source = ReplayFrameSource(cv2, fixture)
    frame = source.read()
    assert np.array_equal(source.read(), frame)
    overlay = annotate_tracks(frame, [{"box": (40, 40, 36, 44), "name": ""},
                                      {"box": (89, 40, 36, 44), "name": "Sol Ring"}], cv2)
    assert overlay[40, 43].tolist() == [60, 191, 255]
    assert overlay[40, 92].tolist() == [40, 220, 100]
    assert not frame.any()


def test_local_preview_displays_saved_frame_and_handles_keys(monkeypatch):
    import pytest

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    from live_scan import PreviewWindow

    window = PreviewWindow()
    try:
        fixture = np.zeros((48, 80, 3), dtype=np.uint8)
        assert window.show(fixture) == ""
        for key in ("c", "r", "a"):
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, unicode=key))
            assert window.show(fixture) == key
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        assert window.show(fixture) == "q"
    finally:
        window.close()


def test_tracking_invalidates_name_when_card_changes_at_same_location():
    from live_scan import track_boxes

    position = (50, 40, 85, 115)
    tracks = track_boxes([], [position], [bytes([25] * 64)])
    tracks[0]["name"] = "Old card"
    same = track_boxes(tracks, [position], [bytes([27] * 64)])
    assert same[0]["name"] == "Old card"
    replaced = track_boxes(same, [position], [bytes([140] * 64)])
    assert replaced[0]["stable"] == 1
    assert not replaced[0]["name"]
