from pathlib import Path
from io import BytesIO

from PIL import Image
from fastapi.testclient import TestClient

import backend.app as backend_app
from backend.app import app


ROOT = Path(__file__).resolve().parents[1]


def test_health_and_identify_auth_guard_with_local_fixture():
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    fixture = ROOT / "data" / "card-images" / "fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg"
    response = client.post(
        "/identify",
        content=fixture.read_bytes(),
        headers={"Content-Type": "image/jpeg"},
    )
    # No API credential is created or sent. Either missing configuration or a
    # configured server that rejects the absent key is the expected guard.
    assert response.status_code in (401, 503)


def test_identify_success_path_with_local_image_and_ephemeral_test_key(monkeypatch):
    # This fake key exists only in the test process; it is not a real service
    # credential and is never written to the environment or a file.
    monkeypatch.setenv(backend_app.API_KEY_ENV, "unit-test-only-not-a-secret")
    monkeypatch.setattr(
        backend_app,
        "detect_cards",
        lambda image: [{
            "image": image,
            "bbox": [0.0, 0.0, 1.0, 1.0],
            "detected": False,
        }],
    )
    monkeypatch.setattr(
        backend_app,
        "identify_image",
        lambda image, **kwargs: {
            "name": "Sol Ring",
            "candidates": [{"name": "Sol Ring", "title_similarity": 1.0, "art_hash_distance": 0}],
            "hash_distance": 0,
            "title_similarity": 1.0,
        },
    )
    payload = BytesIO()
    Image.new("RGB", (32, 48), "white").save(payload, format="PNG")

    response = TestClient(app).post(
        "/identify",
        content=payload.getvalue(),
        headers={
            "Content-Type": "image/png",
            "X-API-Key": "unit-test-only-not-a-secret",
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Sol Ring"
    assert response.json()["cards"][0]["box_detected"] is False
