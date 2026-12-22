from fastapi.testclient import TestClient
from app.main import app

def test_root():
    with TestClient(app) as client:
        assert client.get("/").json()["message"] == "Welcome to Twiggy Genie"

def test_application_health():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "healthy"

def test_database_health():
    with TestClient(app) as client:
        assert client.get("/api/health/db").json()["database"] == "connected"

def test_database_unavailable(monkeypatch):
    with TestClient(app) as client:
        def failing():
            raise ConnectionError("Simulated failure")
        monkeypatch.setattr("app.main.check_database_connection", failing)
        assert client.get("/api/health/db").status_code == 503
