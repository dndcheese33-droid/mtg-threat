"""Regression checks for coplanar recovery and instance scoring."""

from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/recognition"))

from board_quad_metrics import detection, identification
from board_quad_recovery import fit_plane, from_quad, metrics, polygon_iou, recover
from board_quad_scenes import CARD_ASPECT, Print, camera, project, rectangle, render


def test_shared_plane_agrees_on_width_for_tapped_and_rotated_cards():
    extent = np.float32([960, 720])
    homography = camera(np.random.default_rng(97222), extent, "steep")
    centers = [(-2.4, -1.8), (0, -1.8), (2.4, -1.8), (-2.4, 1.4), (0, 1.4), (2.4, 1.4)]
    quads = np.asarray([project(rectangle(center, 1, CARD_ASPECT, angle), homography)
                        for center, angle in zip(centers, (0, .5, 1.55, -1.4, 2.1, 3.), strict=True)])
    plane, anchors = fit_plane(quads, extent)
    assert anchors == len(quads)
    widths, ratio, orthogonal, parallel = metrics(project(quads.reshape(-1, 2), plane).reshape(-1, 4, 2))
    np.testing.assert_allclose(widths, 1, atol=.01)
    assert max(np.abs(ratio)) < .01
    assert max(np.abs(orthogonal).ravel()) < .01
    assert max(np.abs(parallel).ravel()) < .01


def test_search_falls_back_without_anchors_and_recovers_a_distinct_card():
    image = np.full((500, 680, 3), 120, dtype=np.uint8)
    quads = [rectangle(center, 68, 68 * CARD_ASPECT, angle) for center, angle in (
        ((110, 112), .34), ((305, 105), 1.66), ((520, 285), -1.11), ((279, 353), .63))]
    for quad in quads:
        cv2.fillConvexPoly(image, np.rint(quad).astype(np.int32), (225, 225, 225))
    extent = np.float32(image.shape[1::-1])
    baseline = [from_quad(quad, extent) for quad in quads[:3]]
    assert recover(image, baseline[:2])[0] == []
    recovered, diagnostic = recover(image, baseline)
    assert diagnostic["anchors"] == 3
    assert any(polygon_iou(np.asarray(box["quad"]) * extent, quads[-1]) > .90 for box in recovered)


def test_full_visible_and_duplicate_counts_use_physical_instances():
    extent = np.float32([600, 500])
    a = rectangle((135, 135), 84, 128)
    b = rectangle((350, 185), 84, 128)
    part = rectangle((350, 230), 84, 30)
    c = rectangle((135, 300), 84, 128)
    labels = [
        {"id": "a", "quad": a.tolist(), "name": "Sol Ring", "tags": [], "visibility": 1.},
        {"id": "b", "quad": b.tolist(), "name": "Rancor", "tags": ["attachment"], "visibility": .25,
         "visible_polygons": [{"outer": part.tolist(), "holes": []}]},
        {"id": "c", "quad": c.tolist(), "name": "Sol Ring", "tags": [], "visibility": 1.},
        {"id": "hidden", "quad": a.tolist(), "name": "Other", "tags": [], "visibility": 0.},
    ]
    board = {"labels": labels, "size": extent.tolist(), "ignore": [], "split": "test"}
    boxes = [from_quad(a, extent), from_quad(part, extent, partial="visible-rules"), from_quad(c, extent),
             from_quad(a + [2, 1], extent)]
    loc = detection(board, boxes)
    assert (loc["full_matched"], loc["visible_matched"], loc["physical_matched"], loc["extras"], loc["duplicates"]) == (2, 1, 3, 1, 1)
    reader = {"regions": [{**box, "owner": owner} for box, owner in zip(boxes[:3], (0, 1, 0), strict=True)],
              "cards": [{"name": "Sol Ring", "guess": None, "quantity": 2, "candidates": []},
                        {"name": None, "guess": "Rancor", "quantity": 1, "candidates": []}]}
    names = identification(board, reader)
    assert names["confirmed_correct"] == names["quantity_confirmed_correct"] == 2
    assert names["displayed_correct"] == names["quantity_displayed_correct"] == 3
    assert names["exact_displayed_multiset"]


def test_reveal_keeps_instance_ids_and_excludes_the_two_covered_cards(tmp_path):
    path = tmp_path / "print.jpg"
    assert cv2.imwrite(str(path), np.full((140, 100, 3), 128, dtype=np.uint8))
    cards = [Print("print", "Test print", "art", "land", path)]
    _, overview = render(cards, 971600, "overhead", (480, 360), view="paired overview", export=True)
    _, closeup = render(cards, 971600, "overhead", (480, 360), view="reveal", export=True)
    hidden = [label for label in overview if "reveal" in label["tags"]]
    assert len(hidden) == 2
    assert all(label["visibility"] == 0 and label["visible_polygons"] == [] for label in hidden)
    revealed = {label["id"]: label for label in closeup if "reveal" in label["tags"]}
    assert set(revealed) == {label["id"] for label in hidden}
    assert all(label["visibility"] > .90 and all(label["corner_visibility"]) for label in revealed.values())
