"""Receive user-selected iTyrant scan exports on the local network."""

import argparse
from base64 import urlsafe_b64encode
from hashlib import sha256
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import secrets
import socket
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode, urlsplit, urlunsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from src.recognition.import_scan_training import MAX_EXPORT_BYTES, load_frames


ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / ".cache/scan-exports/received"
PAIRING = ROOT / ".cache/scan-receiver"
AAD = b"ityrant-reviewed-scan-v1"
RECEIPT_AAD = b"ityrant-scan-receipt-v1"
NONCE_SIZE = 12
RELAY_PAGE = Path(__file__).with_name("scan_receiver.html")


def store_export(raw, destination):
    bundle = json.loads(raw)
    if not isinstance(bundle, dict) or bundle.get("version") != 1:
        raise ValueError("Expected an iTyrant scan export")
    cards = bundle["summary"]["cards"]
    if not isinstance(cards, list) or len(cards) > 1000:
        raise ValueError("Invalid scan summary")
    for card in cards:
        name = card.get("name")
        quantity = card.get("quantity")
        if (card.get("status") not in {"identified", "guess", "unknown"}
                or card.get("zone") not in {"battlefield", "graveyard"}
                or type(quantity) is not int or not 1 <= quantity <= 9999
                or (name is not None and (not isinstance(name, str) or not 0 < len(name) <= 300))):
            raise ValueError("Invalid card in scan summary")
    training = bundle.get("training")
    frames = sum(1 for _ in load_frames(training)) if training is not None else 0
    if not cards and not frames:
        raise ValueError("No reviewed scans")

    digest = sha256(raw).hexdigest()
    destination.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination, suffix=".tmp", delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(raw)
            output.close()
            os.replace(temp, destination / f"{digest}.json")
        finally:
            output.close()
            temp.unlink(missing_ok=True)
    return {"id": digest[:16], "cards": len(cards), "frames": frames}


def create_receiver(key, destination=INBOX):
    cipher = AESGCM(key)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/receive")
    async def relay():
        return FileResponse(RELAY_PAGE, media_type="text/html", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
                                       "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
        })

    @app.post("/receive")
    async def receive(request: Request):
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "Send a paired scan export")
        body = bytearray()
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_EXPORT_BYTES + NONCE_SIZE + 16:
                    raise HTTPException(413, "Scan export exceeds 100 MB")
                body.extend(chunk)
        except ClientDisconnect:
            raise HTTPException(400, "Upload interrupted") from None
        nonce = bytes(body[:NONCE_SIZE])
        try:
            raw = cipher.decrypt(nonce, memoryview(body)[NONCE_SIZE:], AAD)
        except (InvalidTag, ValueError):
            raise HTTPException(401, "Pair again with this receiver") from None
        try:
            receipt = await run_in_threadpool(store_export, raw, destination)
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            raise HTTPException(422, "Invalid scan export") from None
        receipt["request"] = nonce.hex()
        reply_nonce = secrets.token_bytes(NONCE_SIZE)
        reply = reply_nonce + cipher.encrypt(reply_nonce, json.dumps(receipt).encode(), RECEIPT_AAD)
        return Response(reply, media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    return app


def local_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
        # Select the default network adapter without sending data.
        connection.connect(("192.0.2.1", 9))
        return connection.getsockname()[0]


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="IPv4 address, or auto for the default network adapter")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--site", help="HTTPS iTyrant page for a phone pairing QR code")
    parser.add_argument("--import-file", type=Path, help="Import a scan file received through a share app or USB")
    args = parser.parse_args()
    if args.import_file:
        try:
            if args.import_file.stat().st_size > MAX_EXPORT_BYTES:
                raise ValueError("The scan exceeds 100 MB")
            receipt = store_export(args.import_file.read_bytes(), INBOX)
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
            parser.error(str(error))
        print(f"Saved {receipt['cards']} scan entries and {receipt['frames']} labeled frames to {INBOX}. Receipt {receipt['id']}.")
        return
    host = str(IPv4Address(local_address() if args.host == "auto" else args.host))
    if host == "0.0.0.0":
        parser.error("Choose the computer's Wi-Fi or loopback address")
    if args.site:
        site = urlsplit(args.site)
        if site.scheme != "https" or not site.hostname or site.username or site.password:
            parser.error("--site must be the HTTPS iTyrant page")

    key = secrets.token_bytes(32)
    link = f"http://{host}:{args.port}/receive#" + urlsafe_b64encode(key).decode().rstrip("=")
    PAIRING.mkdir(parents=True, exist_ok=True)
    (PAIRING / "pairing.txt").write_text(link + "\n", encoding="ascii")
    print(f"Pairing link saved to {PAIRING / 'pairing.txt'}", flush=True)
    if args.site:
        import cv2

        paired_page = urlunsplit(site._replace(fragment=urlencode({"scan-receiver": link})))
        pixels = cv2.QRCodeEncoder_create().encode(paired_page)
        pixels = cv2.copyMakeBorder(pixels, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
        pixels = cv2.resize(pixels, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
        qr_path = PAIRING / "pairing.png"
        if cv2.imwrite(str(qr_path), pixels):
            print(f"Open {qr_path} and scan it with the phone.", flush=True)
    print(f"Received scan exports go to {INBOX}", flush=True)
    uvicorn.run(create_receiver(key), host=host, port=args.port, access_log=False)


if __name__ == "__main__":
    main()
