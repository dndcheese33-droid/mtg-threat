"""Verify private scan upload authentication, storage and reimport."""

import base64
from io import BytesIO
import json
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from PIL import Image

from backend import scan_receiver
from src.recognition import import_scan_training


def test_received_scan_can_be_imported_and_retried(tmp_path, monkeypatch):
    image = BytesIO()
    Image.new("RGB", (30, 48), "green").save(image, "JPEG")
    bundle = {"version": 1, "summary": {"cards": [
        {"name": "Sol Ring", "status": "identified", "zone": "battlefield", "quantity": 1},
    ]}, "training": {"version": 1, "coordinateSpace": "normalized image", "frames": [{
        "timestamp": None,
        "image": "data:image/jpeg;base64," + base64.b64encode(image.getvalue()).decode(),
        "annotations": [{"label": "confirmed", "name": "Sol Ring", "quarterTurns": 0,
                         "zone": "battlefield", "quantity": 1,
                         "selection": {"quad": [[0, 0], [1, 0], [1, 1], [0, 1]]}}],
    }]}}
    key = secrets.token_bytes(32)
    cipher = AESGCM(key)
    inbox = tmp_path / "received"
    client = TestClient(scan_receiver.create_receiver(key, inbox))
    headers = {"Content-Type": "application/octet-stream"}

    def send(data):
        nonce = secrets.token_bytes(scan_receiver.NONCE_SIZE)
        raw = json.dumps(data).encode()
        encrypted = cipher.encrypt(nonce, raw, scan_receiver.AAD)
        response = client.post("/receive", content=nonce + encrypted, headers=headers)
        return nonce, response

    assert client.post("/receive", json=bundle).status_code == 415
    assert client.post("/receive", content=b"x" * 32, headers=headers).status_code == 401
    assert send({"version": 1, "summary": {"cards": []}})[1].status_code == 422
    assert not inbox.exists()
    for _ in range(2):
        nonce, response = send(bundle)
        assert response.status_code == 200
        answer = response.content
        receipt = json.loads(cipher.decrypt(answer[:12], answer[12:], scan_receiver.RECEIPT_AAD))
        assert receipt["request"] == nonce.hex() and receipt["frames"] == 1
    saved, = inbox.iterdir()
    assert saved.stem.startswith(receipt["id"])
    assert json.loads(saved.read_bytes()) == bundle
    monkeypatch.setattr(import_scan_training, "CACHE", tmp_path)
    manifest = import_scan_training.import_export(saved, tmp_path / "training")
    saved_labels = json.loads(manifest.read_bytes())
    assert saved_labels["split"] == "training"
    assert saved_labels["frames"][0]["annotations"][0]["name"] == "Sol Ring"
