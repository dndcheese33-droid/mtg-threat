"""Render and label coplanar tabletop cards using locally cached print images."""

import gzip
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from augment_art import fetch_card, independent_card_quad


PROFILES = ("overhead", "steep", "dark sleeves", "fanned lands", "attachments", "clutter", "mixed")
SPLIT_SEEDS = {"train": 240210, "dev": 740300, "test": 971100}
CARD_ASPECT = 88 / 63
SUPPLEMENT_NAMES = (
    "Rancor", "Utopia Sprawl", "Ethereal Armor", "All That Glitters", "Bear Umbra", "Kenrith's Transformation",
    "Plains", "Island", "Swamp", "Forest", "Tatyova, Benthic Druid", "Elvish Mystic", "Mind Stone",
)


def order_key(value):
    return hashlib.sha256(value.encode("utf-8")).digest()


@dataclass(frozen=True)
class Print:
    id: str
    name: str
    artwork: str
    kind: str
    path: Path
    border: str = "unknown"


def card_kind(type_line):
    for key in ("Land", "Aura", "Equipment", "Creature"):
        if key in type_line:
            return key.lower()
    return "permanent" if any(key in type_line for key in ("Artifact", "Enchantment")) else "other"


def supplement_art(source, folder):
    """Optionally fill a small missing category from the local Scryfall manifest."""
    folder.mkdir(parents=True, exist_ok=True)
    candidates = defaultdict(list)
    with gzip.open(source / "data/unique-artwork.jsonl.gz", "rt", encoding="utf-8") as data:
        for row in map(json.loads, data):
            url = row.get("image_uris", {}).get("normal")
            if row["name"] in SUPPLEMENT_NAMES and url and url.startswith("https://cards.scryfall.io/"):
                candidates[row["name"]].append((row["id"], row["name"], url))
    for name in SUPPLEMENT_NAMES:
        for item in sorted(candidates[name], key=lambda item: order_key(item[0]))[:3]:
            path = folder / f"{item[0]}.jpg"
            if path.exists():
                continue
            # Reuse the repository's rate-limited Scryfall downloader.
            downloaded = fetch_card(item)
            if downloaded is None:
                raise RuntimeError(f"Could not download Scryfall printing {item[0]} ({name})")
            downloaded[2].save(path, quality=95)
    return folder


def split_art(source, extra=None):
    """Keep Scryfall illustration IDs and identical cached files within one split."""
    images = {p.stem: p for p in (source / "data/card-images").glob("*.jpg")}
    if extra:
        for card in extra.glob("*.jpg"):
            images.setdefault(card.stem, card)
    # The basic-land artwork cache contains the Battle for Zendikar Mountain printings.
    for card in (source / ".cache/bfz-mountains").glob("*.jpg"):
        images.setdefault("bfz-" + card.stem, card)
    records = {}
    hashes = {}
    for filename in ("unique-artwork.jsonl.gz", "scryfall-oracle-cards.jsonl.gz"):
        with gzip.open(source / "data" / filename, "rt", encoding="utf-8") as stream:
            for line in stream:
                item = json.loads(line)
                card_id = item["id"]
                key = card_id
                if item.get("set") == "bfz" and item["name"] == "Mountain":
                    key = "bfz-" + item.get("collector_number", "")
                path = images.get(key) or images.get(card_id)
                if path is None or card_id in records:
                    continue
                face = (item.get("card_faces") or [{}])[0]
                art = item.get("illustration_id") or face.get("illustration_id") or card_id
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                art = hashes.setdefault(digest, art)
                records[card_id] = Print(card_id, item["name"], art, card_kind(item.get("type_line", "")), path)
    groups = defaultdict(list)
    for card in sorted(records.values(), key=lambda card: order_key(card.id)):
        groups[card.artwork].append(card)
    by_kind = defaultdict(list)
    for group in groups.values():
        by_kind[group[0].kind].append(group)
    parts = {split: [] for split in SPLIT_SEEDS}
    for kind, items in sorted(by_kind.items()):
        items.sort(key=lambda group: order_key(group[0].artwork))
        reserved = max(1, round(.15 * len(items))) if len(items) >= 3 else 0
        for i, group in enumerate(items):
            split = "dev" if i < reserved else "test" if i < 2 * reserved else "train"
            parts[split].extend(group)
    if any(not parts[split] for split in parts):
        raise ValueError("The local cache needs artwork groups for each of train, dev and test")
    return parts


def art_manifest(parts, source):
    return {name: [{"id": card.id, "artwork": card.artwork, "name": card.name,
                    "sha256": hashlib.sha256(card.path.read_bytes()).hexdigest(),
                    "file": (card.path.relative_to(source) if card.path.is_relative_to(source) else card.path).as_posix()}
                   for card in cards] for name, cards in parts.items()}


@dataclass(frozen=True)
class Pose:
    print: Print
    center: tuple
    angle: float
    sleeve: str
    margin: float
    tags: tuple
    id: str


def rotate(points, tilt):
    c, s = np.cos(tilt), np.sin(tilt)
    return np.asarray(points) @ np.array([[c, s], [-s, c]])


def rectangle(center, width, height, angle=0):
    corners = np.asarray([[-width, -height], [width, -height], [width, height], [-width, height]]) / 2
    return np.float32(rotate(corners, angle) + center)


def layout(cards, rng, profile, *, pair=False):
    by_kind = {kind: [p for p in cards if p.kind == kind]
               for kind in ("land", "creature", "equipment", "aura", "permanent")}
    permanents = [p for p in cards if p.kind != "other"] or cards
    fan = profile in ("fanned lands", "mixed") or pair
    attachments = profile in ("attachments", "mixed")
    rows = (rng.uniform(-2, -1.7), rng.uniform(-.30, .03), rng.uniform(1.38, 1.67))
    count = 4 if pair else int(rng.integers(3, 6))
    poses = []

    def card(center, angle, kind=None, tags=(), use=None):
        candidates = by_kind.get(kind) or permanents
        printing = use or candidates[int(rng.integers(len(candidates)))]
        sleeve = rng.choice(["dark", "dark", "light"]) if profile == "dark sleeves" else rng.choice(
            ["none", "dark", "light"], p=[.38, .36, .26])
        margin = 0 if sleeve == "none" else rng.uniform(.018, .065)
        return Pose(printing, tuple(center), angle, str(sleeve), margin, tags, f"c{len(poses)+1:02d}")

    for r, y in enumerate(rows):
        columns = count if r < 2 else max(2, count - int(rng.integers(0, 2)))
        xs = (np.arange(columns) - (columns - 1) / 2) * rng.uniform(1.36, 1.55)
        for c, x in enumerate(xs):
            center = (x + rng.uniform(-.12, .12), y + rng.uniform(-.17, .17))
            tapped = not pair and rng.random() < .24
            angle = ((np.pi / 2 if tapped else 0) + rng.normal(0, .13)
                     if pair or rng.random() < .78 else rng.uniform(-np.pi, np.pi))
            tags = (("distant",) if r == 0 and profile in ("steep", "mixed") else ()) + (("tapped",) if tapped else ())
            kind = ("creature", "permanent", "land")[r]
            if attachments and r == 1 and c in (1, 2):
                attachment = card(np.asarray(center) + rotate([.13, .82], angle), angle + rng.uniform(-.13, .13),
                                  "equipment" if c == 1 else "aura", ("attachment",))
                poses.append(attachment)
                tags += ("host",)
            if fan and r == 2 and c == 0:
                back = card(center, angle, "land", (*tags, "pile"))
                poses.append(back)
                poses.append(card(np.asarray(center) + rotate([.32, .27], angle),
                                  angle + .10, "land", (*tags, "pile"), use=back.print))
                center = np.asarray(center) + rotate([.53, .61], angle)
                angle += .17
                tags += ("pile",)
            if pair and r == 1 and c in (1, 2):
                beneath = card(center, angle, "land" if c == 1 else "equipment", ("reveal",))
                poses.append(replace(beneath, sleeve="none", margin=0))
                tags += ("movable host",)
            repeated = poses[-1].print if "pile" in tags else None
            poses.append(card(center, angle, kind, tags, repeated))
    return poses


def project(points, matrix):
    return cv2.perspectiveTransform(np.float32(points)[None], np.asarray(matrix, dtype=np.float64))[0]


def camera(rng, size, profile):
    """Map a world plane to pixels with one pinhole camera and a rolled sensor."""
    width, height = size
    elevations = (20, 37) if profile in ("steep", "mixed") else (65, 86) if profile == "overhead" else (44, 74)
    elevation = np.deg2rad(rng.uniform(*elevations))
    yaw = rng.uniform(-.18, .18)
    roll = rng.uniform(-.13, .13)
    distance = rng.uniform(5.9, 8.6)
    c, s = np.cos(yaw), np.sin(yaw)
    cr, sr = np.cos(roll), np.sin(roll)
    world = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    view = np.array([[1, 0, 0], [0, np.sin(elevation), 0], [0, -np.cos(elevation), distance]])
    sensor = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    plane = sensor @ view @ world
    corners = project(rectangle((0, 0), 8.35, 5.75), plane)
    dx, dy = np.ptp(corners, axis=0)
    scale = min(width / dx, height / dy) * rng.uniform(.81, .98)
    center = (corners.max(axis=0) + corners.min(axis=0)) / 2
    offset = np.float64(size) / 2 - center * scale
    intrinsic = np.array([[scale, 0, offset[0]], [0, scale, offset[1]], [0, 0, 1]])
    return intrinsic @ plane


def table_image(rng, profile):
    shade = rng.integers(30, 191, 3).astype(np.float32)
    width, height = 520, 400
    broad = cv2.resize(rng.normal(0, 14, (18, 23)).astype(np.float32), (width, height),
                       interpolation=cv2.INTER_CUBIC)
    grain = rng.normal(0, rng.uniform(2, 6), (height, width))
    table = np.uint8(np.clip(shade + (broad + grain)[..., None], 0, 255))
    if rng.random() < .60:
        for _ in range(int(rng.integers(3, 14))):
            x, y = [int(i) for i in rng.integers((0, 0), (width, height))]
            r, d = [int(i) for i in rng.integers((25, 8), (150, 80))]
            color = tuple(float(i) for i in np.clip(shade + rng.normal(0, 28, 3), 0, 255))
            cv2.ellipse(table, (x, y), (r, d), int(rng.integers(180)), 0, 360, color, 2)
    count = 11 if profile in ("clutter", "mixed") else 4
    for _ in range(count):
        x, y = (int(i) for i in rng.integers((130, 110), (390, 290)))
        color = tuple(int(i) for i in rng.integers(10, 230, 3))
        if rng.random() < .55:
            cv2.circle(table, (x, y), int(rng.integers(3, 10)), color, -1, cv2.LINE_AA)
            cv2.circle(table, (x-1, y-1), 2, (225, 225, 225), -1, cv2.LINE_AA)
        else:
            angle = rng.uniform(-np.pi, np.pi)
            cv2.fillConvexPoly(table, rectangle((x, y), 15, 20, angle).astype(int), color, cv2.LINE_AA)
            cv2.polylines(table, [rectangle((x, y), 11, 14, angle).astype(np.int32)],
                          True, (50, 50, 50), 1, cv2.LINE_AA)
    return table


@lru_cache(maxsize=256)
def texture(path):
    data = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if data is None:
        raise ValueError(f"Unable to decode {path.name}")
    return cv2.resize(data, (126, 176), interpolation=cv2.INTER_AREA)


def composite(board, image, quad):
    """Warp a surface into its small clipped image ROI and return that ROI."""
    height, width = board.shape[:2]
    x, y = np.maximum(0, np.floor(quad.min(axis=0))).astype(int)
    x2, y2 = np.minimum([width, height], np.ceil(quad.max(axis=0)) + 1).astype(int)
    if x2 <= x or y2 <= y:
        return None
    height_in, width_in = image.shape[:2]
    square = np.float32([[0, 0], [width_in - 1, 0], [width_in - 1, height_in - 1], [0, height_in - 1]])
    local = np.float32(quad - [x, y])
    matrix = cv2.getPerspectiveTransform(square, local)
    warped = cv2.warpPerspective(image, matrix, (x2 - x, y2 - y), borderMode=cv2.BORDER_REPLICATE)
    mask = cv2.fillConvexPoly(np.zeros(warped.shape[:2], np.uint8), np.rint(local).astype(np.int32), 1).astype(bool)
    roi = np.s_[y:y2, x:x2]
    board[roi][mask] = warped[mask]
    return roi, mask


def visibility(mask, offset, quad, export):
    pixel_count = int(mask.sum())
    fraction = min(1., pixel_count / max(1., cv2.contourArea(quad)))
    if not pixel_count:
        return fraction, [False] * 4, None, None, []
    points = cv2.findNonZero(np.uint8(mask))
    x, y, w, h = cv2.boundingRect(points)
    origin = np.asarray(offset)
    corners = []
    for corner in quad:
        # Sample just inside the printed face so rasterization of the perimeter is stable.
        local = np.rint(corner + .045 * (quad.mean(axis=0) - corner) - origin).astype(int)
        a, b = local
        corners.append(bool(0 <= a < mask.shape[1] and 0 <= b < mask.shape[0] and mask[b, a]))
    polygons = []
    if export:
        contours, hierarchy = cv2.findContours(np.uint8(mask), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        nodes = hierarchy[0]
        shape = lambda contour: (cv2.approxPolyDP(contour, .8, True)[:, 0] + origin).tolist()
        polygons = [{"outer": shape(contour), "holes": [shape(hole) for j, hole in enumerate(contours)
                     if nodes[j, 3] == i and cv2.contourArea(hole) >= 4]}
                    for i, contour in enumerate(contours) if nodes[i, 3] < 0 and cv2.contourArea(contour) >= 4]
    return fraction, corners, [int(x + origin[0]), int(y + origin[1]), w, h], (points[:, 0].mean(axis=0) + origin).tolist(), polygons


def render(cards, seed, profile, size, *, independent=False, export=False, view="overview"):
    """Return BGR pixels and full, sleeve, visible-region and corner-visibility labels."""
    if view not in ("overview", "paired overview", "reveal"):
        raise ValueError(view)
    if independent and view != "overview":
        raise ValueError("Clarification fixtures require a shared camera")
    rng = np.random.default_rng(seed)
    poses = layout(cards, rng, profile, pair=view != "overview")
    matrix = camera(rng, size, profile)
    dark, light = int(rng.integers(8, 39)), int(rng.integers(178, 239))
    table = table_image(rng, profile)
    if view == "reveal":
        selection = [pose.center for pose in poses if "reveal" in pose.tags]
        center = np.mean(selection, axis=0)
        corners = project(rectangle(center, 4.55, 3.75), matrix)
        zoom = min(np.asarray(size) / np.ptp(corners, axis=0)) * .96
        tx, ty = np.asarray(size) / 2 - zoom * corners.mean(axis=0)
        matrix = np.array([[zoom, 0, tx], [0, zoom, ty], [0, 0, 1]]) @ matrix
        poses = [replace(pose, center=(pose.center[0] + 8, pose.center[1] - 3))
                 if "movable host" in pose.tags else pose for pose in poses]
    src = np.float32([[0, 0], [519, 0], [519, 399], [0, 399]])
    table_corners = project(rectangle((0, 0), 13, 9.5), matrix)
    board = cv2.warpPerspective(table, cv2.getPerspectiveTransform(src, table_corners), size,
                                borderMode=cv2.BORDER_REPLICATE)
    owner = np.zeros(board.shape[:2], np.uint16)
    orientations = np.random.default_rng(seed + 411)
    projected = []
    for i, pose in enumerate(poses, 1):
        outer_w, outer_h = 1 + 2 * pose.margin, CARD_ASPECT + 2 * pose.margin
        outer = project(rectangle(pose.center, outer_w, outer_h, pose.angle), matrix)
        if independent:
            width = np.sqrt(max(1., cv2.contourArea(outer)) * outer_w / outer_h)
            across = outer[1] - outer[0] + outer[2] - outer[3]
            outer = independent_card_quad(orientations, width, width * outer_h / outer_w,
                                          -np.arctan2(across[1], across[0]), outer.mean(axis=0))
        transform = cv2.getPerspectiveTransform(rectangle((0, 0), outer_w, outer_h), outer)
        inner = project(rectangle((0, 0), 1, CARD_ASPECT), transform)
        if pose.margin:
            shade = dark if pose.sleeve == "dark" else light
            region = composite(board, np.full((4, 4, 3), shade, np.uint8), outer)
            if region:
                roi, mask = region
                owner[roi][mask] = 0
        region = composite(board, texture(pose.print.path), inner)
        if region:
            roi, mask = region
            owner[roi][mask] = i
        projected.append((pose, outer, inner, region[0] if region else None))
    labels = []
    for i, (pose, outer, inner, roi) in enumerate(projected, 1):
        fraction, corner, bounds, center, polygons = visibility(
            owner[roi] == i, (roi[1].start, roi[0].start), inner, export) if roi else (0., [False]*4, None, None, [])
        labels.append({"id": pose.id, "name": pose.print.name, "printing": pose.print.id, "quad": inner.tolist(),
                       "border": pose.print.border,
                       "sleeve_quad": outer.tolist(), "visibility": fraction, "corner_visibility": corner,
                       "visible_bounds": bounds, "visible_center": center, "visible_polygons": polygons,
                       "tags": [*pose.tags, f"{pose.sleeve} sleeve"]})
    board = photometry(board, rng, profile)
    return board, labels


def photometry(board, rng, profile):
    height, width = board.shape[:2]
    y, x = np.ogrid[0:height, 0:width]
    shade = .88 + rng.uniform(-.52, .52) * (y / height - .5) + rng.uniform(-.50, .50) * (x / width - .5)
    if profile == "overhead":
        strength, blur, quality = rng.uniform(0, 32), rng.uniform(.25, .65), int(rng.integers(81, 97))
    else:
        strength, blur, quality = rng.uniform(15, 134), rng.uniform(.35, 1.05), int(rng.integers(46, 93))
    glare_x, glare_y = rng.uniform(.15, .85, 2)
    light = strength * np.exp(-(((x / width - glare_x) / .14) ** 2 + ((y / height - glare_y) / .065) ** 2) / 2)
    board = np.uint8(np.clip(board * shade[..., None] * rng.uniform(.83, 1.20, (1, 1, 3)) + light[..., None], 0, 255))
    board = cv2.GaussianBlur(board, (0, 0), blur * max(.6, width / 650))
    if rng.random() < .23:
        board = cv2.filter2D(board, -1, np.eye(3, dtype=np.float32) / 3)
    _, encoded = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return cv2.imdecode(encoded, cv2.IMREAD_COLOR)
