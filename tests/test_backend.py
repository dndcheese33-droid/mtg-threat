from pathlib import Path

from fastapi.testclient import TestClient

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
