"""Expand the production reference using crops from synthetic multi-card boards."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from threading import Lock, local
import time
import zlib

import cv2
import numpy as np
from PIL import Image
import requests

from art_match import AUGMENTED, LOCAL, ROOT, descriptor
from build_art_index import HEADERS, entries

TAGS = ("clean", "table", "hard", "extreme")
HTTP = local()
RATE_LIMIT = Lock()
last_request = 0.0


def independent_card_quad(rng, width, height, tilt, center):
    """Place a rectangle with the legacy independent corner jitter."""
    basis = np.array([[np.cos(tilt), -np.sin(tilt)], [np.sin(tilt), np.cos(tilt)]])
    base = np.float32([[-width/2, -height/2], [width/2, -height/2],
                       [width/2, height/2], [-width/2, height/2]])
    return (base @ basis + center + rng.uniform(-.09, .09, (4, 2)) * width).astype(np.float32)


def render_board(cards, seed, level, *, card_width=None, sleeve=None, clutter=False, content_quads=None):
    """Render a synthetic board and return the camera image and planted card geometry."""
    rng = np.random.default_rng(seed)
    width = card_width or (138, 97, 62)[level]
    height = round(width * 1.4)
    distance = width * (1.13, .91, .74)[level]
    frame_width = round(width * 2 + distance * (len(cards) - 1))
    frame_height = round(height * 2.12)
    background = rng.integers(24, 205, (1, 1, 3))
    noise = rng.normal(0, 4 + level * 3, (frame_height, frame_width, 1))
    board = np.clip(background + noise, 0, 255).astype(np.uint8)
    if clutter:
        for _ in range(3):
            center = (int(rng.integers(frame_width)), int(rng.integers(frame_height)))
            color = tuple(int(value) for value in rng.integers(15, 215, 3))
            cv2.circle(board, center, int(rng.integers(width // 9, width // 3)), color, -1)
        center = (int(rng.integers(frame_width)), int(rng.integers(frame_height)))
        size = (round(width * rng.uniform(.45, 1.14)), round(height * rng.uniform(.35, .9)))
        corners = cv2.boxPoints((center, size, float(rng.uniform(-25, 25))))
        color = tuple(int(value) for value in rng.integers(15, 215, 3))
        cv2.fillConvexPoly(board, np.int32(corners), color)
    quads = []
    square = np.float32([[0, 0], [159, 0], [159, 223], [0, 223]])
    for i, (_, _, image) in enumerate(cards):
        rgb = np.asarray(image.resize((160, 224), Image.Resampling.BILINEAR))
        inset = 0
        if sleeve is not None:
            inset = int(rng.integers(4, 10))
            sleeve_image = np.full_like(rgb, sleeve)
            sleeve_image[inset:-inset, inset:-inset] = cv2.resize(rgb, (160-2*inset, 224-2*inset))
            rgb = sleeve_image
        turns = ((0, 0, 90), (0, 180, 90), (0, 180, 0))[level]
        tilt = np.deg2rad(rng.choice(turns) + rng.uniform(-16, 16))
        center = [width + i * distance, frame_height * (.49 + rng.uniform(-.10, .10))]
        quad = independent_card_quad(rng, width, height, tilt, center)
        matrix = cv2.getPerspectiveTransform(square, quad)
        if content_quads is not None:
            content = np.float32([[inset, inset], [159 - inset, inset],
                                  [159 - inset, 223 - inset], [inset, 223 - inset]])
            content_quads.append(cv2.perspectiveTransform(content[None], matrix)[0])
        warped = cv2.warpPerspective(rgb, matrix, (frame_width, frame_height))
        mask = cv2.fillConvexPoly(np.zeros(board.shape[:2], np.uint8), np.int32(quad), 255).astype(bool)
        board[mask] = warped[mask]
        quads.append(quad)
    gain = rng.uniform(.83, 1.17, (1, 1, 3)) if level == 0 else rng.uniform(.55, 1.47, (1, 1, 3))
    board = np.clip(board * gain, 0, 255).astype(np.uint8)
    glare = np.zeros(board.shape[:2], np.uint8)
    center = (int(rng.integers(frame_width // 4, 3 * frame_width // 4)), frame_height // 2)
    cv2.ellipse(glare, center, (width + 6, 9 + level * 14), -20, 0, 360, (35, 83, 166)[level], -1)
    board = cv2.add(board, cv2.cvtColor(cv2.GaussianBlur(glare, (0, 0), 7), cv2.COLOR_GRAY2RGB))
    board = cv2.GaussianBlur(board, (0, 0), (.45, 1.25, 2.15)[level])
    _, compressed = cv2.imencode(".jpg", board, [cv2.IMWRITE_JPEG_QUALITY, (80, 48, 24)[level]])
    board = cv2.imdecode(compressed, cv2.IMREAD_COLOR)
    return board, quads, square, rng


def boards(cards, seed, level):
    """Recover crop variants from perturbed quadrilaterals on a synthetic board."""
    board, quads, square, rng = render_board(cards, seed, level)
    for quad in quads:
        shifted = (quad + rng.uniform(-1.4 - level, 1.4 + level, (4, 2))).astype(np.float32)
        crop = cv2.warpPerspective(board, cv2.getPerspectiveTransform(shifted, square), (160, 224))
        yield Image.fromarray(crop)


def train_batch(cards):
    seed = zlib.crc32("|".join(card[0] for card in cards).encode())
    for id_, name, image in cards:
        yield [id_ + ":clean", name, descriptor(image).hex()]
    for level, tag in enumerate(TAGS[1:]):
        for (id_, name, _), crop in zip(cards, boards(cards, seed + level, level)):
            yield [id_ + ":" + tag, name, descriptor(crop).hex()]


def local_cards():
    names = {id_: name for id_, name, _ in json.loads(LOCAL.read_text(encoding="utf-8"))}
    for item in json.loads((ROOT / "data/test-labels.json").read_text(encoding="utf-8")):
        path = ROOT / item["image"]
        if path.is_file():
            with Image.open(path) as image:
                yield path.stem, item["name"], image.convert("RGB")
    for path in sorted((ROOT / "data/card-images").glob("*.jpg")):
        if path.stem in names:
            with Image.open(path) as image:
                yield path.stem, names[path.stem], image.convert("RGB")


def fetch_card(job):
    global last_request
    id_, name, url = job
    try:
        if not hasattr(HTTP, "session"):
            HTTP.session = requests.Session()
            HTTP.session.headers.update(HEADERS)
        with RATE_LIMIT:
            remaining = .105 - (time.monotonic() - last_request)
            if remaining > 0:
                time.sleep(remaining)
            last_request = time.monotonic()
        with HTTP.session.get(url, timeout=(8, 16)) as response:
            response.raise_for_status()
            with Image.open(BytesIO(response.content)) as image:
                return id_, name, image.convert("RGB")
    except (requests.RequestException, OSError, ValueError):
        return None


def main():
    from export_art_index import export_augmented

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Stream every image in the local Unique Artwork manifest")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    seen = set()
    if AUGMENTED.exists():
        with AUGMENTED.open("rb+") as source:
            while line := source.readline():
                if not line.endswith(b"\n"):
                    source.seek(-len(line), 1)
                    source.truncate()
                    break
                seen.add(json.loads(line)[0])
    count = 0

    def consume(cards, output):
        nonlocal count
        for row in train_batch(cards):
            if row[0] not in seen:
                output.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                seen.add(row[0])
        count += len(cards)

    with AUGMENTED.open("a", encoding="utf-8", newline="\n", buffering=1) as output:
        group = []
        for card in local_cards():
            if all(card[0] + ":" + tag in seen for tag in TAGS):
                continue
            group.append(card)
            if len(group) == 3:
                consume(group, output)
                group = []
        if group:
            consume(group, output)
        if args.full:
            pending = {job[0]: job for job in entries() if not all(job[0] + ":" + tag in seen for tag in TAGS)}
            from index_paper_prints import paper_prints

            with requests.Session() as session:
                session.headers.update(HEADERS)
                for name in ("Magda, Brazen Outlaw", "Cavern of Souls"):
                    for card in paper_prints(session, name):
                        id_ = card["id"]
                        url = card.get("image_uris", {}).get("normal")
                        if url and not all(id_ + ":" + tag in seen for tag in TAGS):
                            pending[id_] = (id_, name, url)
            print(f"{len(pending):,} artwork images pending", flush=True)
            with ThreadPoolExecutor(max_workers=6) as pool:
                for attempt in range(3):
                    if not pending:
                        break
                    queue = list(pending.values())
                    for start in range(0, len(queue), 12):
                        batch = []
                        for job in queue[start:start+12]:
                            batch.append(pool.submit(fetch_card, job))
                        cards = [card for task in batch if (card := task.result()) is not None]
                        for i in range(0, len(cards), 3):
                            consume(cards[i:i+3], output)
                        for id_, _, _ in cards:
                            pending.pop(id_, None)
                        if start % 1200 == 0:
                            print(f"{len(seen):,} vectors saved; {len(pending):,} art images pending", flush=True)
            if pending:
                print(f"{len(pending):,} artworks remain; rerun --full to resume", flush=True)
            else:
                print("Full artwork augmentation complete", flush=True)
    with AUGMENTED.open(encoding="utf-8") as source:
        rows = [json.loads(line) for line in source]
    export_augmented(rows)
    print(f"{count:,} new card images processed; {len(rows):,} expanded vectors exported")


if __name__ == "__main__":
    main()
