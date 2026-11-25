"""Small local-only image identification API."""

import io
import hmac
import os
import sys
import time
from collections import deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, UnidentifiedImageError


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "recognition"))
from recognize import identify_image  # noqa: E402
from detect_cards import detect_cards  # noqa: E402

API_KEY_ENV = "MTG_THREAT_API_KEY"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
RATE_LIMIT = 30
RATE_WINDOW = 60
client_requests = {}

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
allowed_origin = os.environ.get("MTG_ALLOWED_ORIGIN")
if allowed_origin:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[allowed_origin],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key"],
        max_age=600,
    )


def check_rate_limit(client_key, now=None):
    now = time.monotonic() if now is None else now
    if client_key not in client_requests and len(client_requests) >= 1024:
        oldest = min(client_requests, key=lambda key: client_requests[key][-1] if client_requests[key] else now)
        del client_requests[oldest]
    recent = client_requests.setdefault(client_key, deque())
    while recent and now - recent[0] >= RATE_WINDOW:
        recent.popleft()
    if len(recent) >= RATE_LIMIT:
        return False
    recent.append(now)
    return True


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/identify")
async def identify(request: Request):
    expected_key = os.environ.get(API_KEY_ENV)
    if not expected_key:
        raise HTTPException(status_code=503, detail="Identification is not configured")
    if not hmac.compare_digest(request.headers.get("X-API-Key", ""), expected_key):
        raise HTTPException(status_code=401, detail="Invalid API key")

    client_key = request.client.host if request.client else "unknown"
    if not check_rate_limit(client_key):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=415, detail="Send an image body")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Image must be between 1 byte and 8 MiB")
        chunks.append(chunk)
    body = b"".join(chunks)
    if not body:
        raise HTTPException(status_code=413, detail="Image must be between 1 byte and 8 MiB")

    try:
        image = Image.open(io.BytesIO(body))
        if image.width * image.height > 20_000_000:
            raise HTTPException(status_code=413, detail="Image dimensions are too large")
        image.verify()
        image = Image.open(io.BytesIO(body)).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid image") from None
    try:
        cards = []
        for region in detect_cards(image):
            try:
                match = identify_image(region["image"], prewarped=region["detected"])
            except LookupError:
                match = {"name": "", "candidates": [], "hash_distance": None}
            cards.append({**match, "bbox": region["bbox"], "box_detected": region["detected"]})
        names = [card["name"] for card in cards if card["name"]]
        if not names:
            raise HTTPException(status_code=422, detail="No confident card name found")
        return {"name": names[0], "cards": cards}
    except LookupError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None

