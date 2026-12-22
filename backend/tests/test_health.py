from fastapi.testclient import TestClient

from app.main import app


def test_root():
    with TestClient(app) as client:
        response = client.get("/")

        assert response.status_code == 200
        assert response.json()["message"] == "Welcome to Twiggy Genie"


def test_application_health():
    with TestClient(app) as client:
        response = client.get("/api/health")

        assert response.status_code == 200
        assert response.json()["status"] == "healthy"


def test_database_health():
    with TestClient(app) as client:
        response = client.get("/api/health/db")

        assert response.status_code == 200
        assert response.json()["database"] == "connected"


def test_database_unavailable(monkeypatch):
    with TestClient(app) as client:

        def failing_connection():
            raise ConnectionError("Simulated database failure")

        monkeypatch.setattr(
            "app.main.check_database_connection",
            failing_connection,
        )

        response = client.get("/api/health/db")

        assert response.status_code == 503
        assert response.json()["database"] == "disconnected"
