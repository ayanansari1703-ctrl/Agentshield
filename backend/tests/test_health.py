from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

VITE_ORIGIN = "http://localhost:5173"
UNKNOWN_ORIGIN = "http://evil.example"


def test_health_returns_ok():
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_allows_vite_dev_server_origin():
    response = client.get("/api/health", headers={"Origin": VITE_ORIGIN})

    assert response.headers["access-control-allow-origin"] == VITE_ORIGIN


def test_health_does_not_allow_unknown_origin():
    response = client.get("/api/health", headers={"Origin": UNKNOWN_ORIGIN})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_preflight_allows_vite_dev_server_origin():
    response = client.options(
        "/api/health",
        headers={"Origin": VITE_ORIGIN, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == VITE_ORIGIN
    assert "GET" in response.headers["access-control-allow-methods"]


def test_preflight_rejects_unknown_origin():
    response = client.options(
        "/api/health",
        headers={"Origin": UNKNOWN_ORIGIN, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
