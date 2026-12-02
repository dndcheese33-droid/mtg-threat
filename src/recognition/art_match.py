"""Image-first descriptors and scoring shared with the browser index."""

import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "data/art_index.jsonl"
AUGMENTED = ROOT / "data/augmented_art.jsonl"
LANDS = ROOT / "data/basic_land_art.jsonl"
LOCAL = ROOT / "src/recognition/art_seed.json"


def _bits(values):
    return np.packbits(np.asarray(values).reshape(-1)).tobytes()


def descriptor(image, full_bleed=False, *, bilinear=False):
    rgb = np.asarray(image.convert("RGB").resize((160, 224), Image.Resampling.BILINEAR))
    art = rgb[28:186, 12:148] if full_bleed else rgb[32:116, 16:144]
    whole = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    interpolation = cv2.INTER_LINEAR if bilinear else cv2.INTER_AREA
    # Canvas scales color pixels before converting them to gray.
    source = art if bilinear else cv2.cvtColor(art, cv2.COLOR_RGB2GRAY)
    parts = []
    for scale in (16, 32):
        scaled = cv2.resize(source, (scale, scale), interpolation=interpolation)
        if bilinear:
            scaled = cv2.cvtColor(scaled, cv2.COLOR_RGB2GRAY)
        dh = cv2.resize(scaled, (9, 8), interpolation=interpolation)
        coef = cv2.dct(scaled.astype(np.float32))[:8, :8].flatten()
        coef[0] = 0
        parts.extend((_bits(dh[:, :-1] > dh[:, 1:]), _bits(coef > np.median(coef))))
    coarse = cv2.resize(whole, (9, 8), interpolation=interpolation)
    parts.append(_bits(coarse[:, :-1] > coarse[:, 1:]))
    for channel in range(3):
        hist = np.bincount((art[..., channel] // 64).ravel(), minlength=4)
        parts.append(np.round(255 * hist / hist.sum()).astype(np.uint8).tobytes())
    return b"".join(parts)


@lru_cache(maxsize=3)
def _load(version, seed_only):
    rows = json.loads(LOCAL.read_text(encoding="utf-8")) if LOCAL.exists() else []
    if INDEX.exists() and not seed_only:
        with INDEX.open(encoding="utf-8") as source:
            rows.extend(json.loads(line) for line in source if line.strip() and line.endswith("\n"))
    by_print = {row[0]: row for row in rows}
    if not by_print:
        return (), (), np.empty((0, 52), dtype=np.uint8)
    ids, names, data = zip(*by_print.values())
    return ids, names, np.frombuffer(b"".join(map(bytes.fromhex, data)), dtype=np.uint8).reshape(-1, 52)


@lru_cache(maxsize=1)
def _load_augmented(stamp):
    with AUGMENTED.open(encoding="utf-8") as source:
        rows = [json.loads(line) for line in source if line.endswith("\n")]
    if not rows:
        return (), (), np.empty((0, 52), dtype=np.uint8), 0
    ids, labels, vectors = zip(*rows)
    penalties = np.asarray([.012 if key.endswith(":clean") else .035 if key.endswith(":extreme") else .022 for key in ids])
    data = np.frombuffer(b"".join(map(bytes.fromhex, vectors)), dtype=np.uint8).reshape(-1, 52)
    return ids, labels, data, penalties


@lru_cache(maxsize=1)
def _load_lands(stamp):
    with LANDS.open(encoding="utf-8") as source:
        rows = {row[0]: row[:3] for line in source if line.endswith("\n") and (row := json.loads(line))}
    if not rows:
        return (), (), np.empty((0, 52), dtype=np.uint8)
    ids, labels, vectors = zip(*rows.values())
    data = np.frombuffer(b"".join(map(bytes.fromhex, vectors)), dtype=np.uint8).reshape(-1, 52)
    return ids, labels, data


POPCOUNT = np.array([i.bit_count() for i in range(256)], dtype=np.uint8)


def image_matches(views, names=None, exclude=(), seed_only=False, expanded=False, full_bleed=False):
    seed_stamp = LOCAL.stat().st_mtime_ns if LOCAL.exists() else 0
    # A running crawl appends several rows per second. Pin each in-memory
    # snapshot for a short interval so every tracked box does not reparse it.
    crawl_stamp = INDEX.stat().st_mtime_ns // 30_000_000_000 if not seed_only and INDEX.exists() else 0
    ids, labels, data = _load((seed_stamp, crawl_stamp), seed_only)
    penalty = 0
    if full_bleed:
        if seed_only or not LANDS.exists():
            return []
        ids, labels, data = _load_lands(LANDS.stat().st_mtime_ns)
    elif expanded:
        if seed_only or not AUGMENTED.exists():
            return []
        ids, labels, data, penalty = _load_augmented(AUGMENTED.stat().st_mtime_ns // 30_000_000_000)
    if not len(data):
        return []
    scores = np.zeros(len(data))
    for view in views:
        query = np.frombuffer(descriptor(view, full_bleed=full_bleed), dtype=np.uint8)
        disagreements = POPCOUNT[data[:, :40] ^ query[:40]]
        art = disagreements[:, :32].sum(axis=1) / 256
        whole = disagreements[:, 32:].sum(axis=1) / 64
        histogram = (np.abs(data[:, 40:].astype(np.int16) - query[40:]).sum(axis=1)) / 1530
        scores = np.maximum(scores, 1 - .62 * art - .23 * whole - .15 * histogram - penalty)
    unique = {}
    denied = set(exclude)
    legal = set(names) if names is not None else None
    for i in np.argsort(-scores, kind="stable"):
        name = labels[i]
        if ids[i].split(":", 1)[0] not in denied and (legal is None or name in legal):
            unique.setdefault(name, float(scores[i]))
        if len(unique) >= 15:
            break
    return list(unique.items())
