"""Regression checks for one-to-one card corner scoring."""

from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/recognition"))

from board_corner_metrics import aggregate, ordered_pair, score_frame


SIZE = np.array([300, 240])
CARD = np.array([[35, 30], [95, 30], [95, 120], [35, 120]])


def card_label(identifier, quad, corners=None, **details):
    return {"id": identifier, "quad": quad.tolist(), "tags": [], "visibility": 1.,
            "corner_visibility": corners, **details}


def box(quad, **details):
    return {"quad": (quad / SIZE).tolist(), **details}


def test_corner_correspondence_accepts_different_start_and_winding():
    truth = np.array([[39, 24], [91, 36], [103, 119], [24, 106]])
    estimate = truth + [[3, 4], [0, 0], [-6, -8], [0, 2]]
    changed_order = np.roll(estimate[::-1], 2, axis=0)
    np.testing.assert_allclose(ordered_pair(truth, changed_order), [5, 0, 10, 2])


def test_hidden_corner_controls_all_four_pass_and_misses_stay_in_denominator():
    second = CARD + [150, 0]
    labels = [
        card_label("occluded", CARD, [True, True, False, True], visibility=.50),
        card_label("missed", second, [True, False, True, True], visibility=.66),
        card_label("fully covered", CARD, [False] * 4, visibility=0),
        card_label("ignored border", second, [True] * 4, evaluation=False),
    ]
    moved = CARD.copy()
    moved[2] += [9, 0]
    result = score_frame({"size": SIZE.tolist(), "labels": labels}, [box(moved)])
    occluded, missed = result["labels"]
    assert occluded["error_px"] == pytest.approx([0, 0, 9, 0])
    assert missed["box"] is None
    assert missed["error_px"] is None

    scores = aggregate(result["labels"])
    assert scores["all"] == scores["occluded"] == {
        "cards": 2, "associated": 1, "passes": {"0.05": 0, "0.1": 0, "0.2": 1},
    }
    assert scores["corners"]["visible"]["pass_10pct"] == 3
    assert scores["corners"]["occluded"]["count"] == 2
    assert scores["corners"]["occluded"]["associated"] == 1
    assert scores["corners"]["occluded"]["p95_px"] == pytest.approx(9)


def test_strip_needs_full_quad_and_does_not_claim_other_cards():
    other = CARD + [20, 5]
    strip = CARD + [[0, 0], [0, 0], [0, -70], [0, -70]]
    labels = [
        card_label("visible", CARD, [True] * 4),
        card_label("occluded", other, [False, True, True, False]),
        card_label("archived strip", strip, None, partial=True),
    ]
    result = score_frame({"size": SIZE.tolist(), "labels": labels}, [
        box(strip, partial="visible-title"),
        box(strip, partial="visible-title", full_quad=(other / SIZE).tolist()),
    ])
    assert [(row["id"], row["box"]) for row in result["labels"]] == [("visible", None), ("occluded", 1)]
    assert result["proposals_without_full_quad"] == 1
    assert result["unassociated_full_quad_proposals"] == 0


def test_off_image_corner_group_is_separate_from_occlusion():
    clipped = CARD - [50, 0]
    label = card_label("clipped", clipped, [False, True, True, False])
    result = score_frame({"size": SIZE.tolist(), "labels": [label]}, [box(clipped)])
    assert result["labels"][0]["corner_status"] == ["outside", "visible", "visible", "outside"]
    scores = aggregate(result["labels"])
    assert scores["occluded"]["cards"] == 0
    assert scores["corners"]["outside"]["pass_10pct"] == 2
