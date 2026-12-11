from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.db import session_scope
from app.main import app
from app.providers.mock_provider import MockCostProvider
from app.sync import sync_costs


def seed():
    today = datetime.now(UTC).date()
    with session_scope() as session:
        sync_costs(session, MockCostProvider(), today - timedelta(days=6), today)


def test_healthz():
    with TestClient(app) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_daily_costs_api_returns_series_per_model():
    seed()
    with TestClient(app) as client:
        body = client.get("/api/costs/daily?days=7").json()
    assert len(body["labels"]) == 7
    assert {s["model"] for s in body["series"]} == {
        "claude-haiku-5-5",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
    }
    assert body["kpis"]["last_7_days"] > 0


def test_dashboard_renders():
    seed()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "Daily cost by model" in response.text


def test_dashboard_requires_login_when_configured(monkeypatch):
    monkeypatch.setenv("DASHBOARD_USERNAME", "admin")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "s3cret")
    with TestClient(app) as client:
        assert client.get("/").status_code == 401
        assert client.get("/", auth=("admin", "wrong")).status_code == 401
        assert client.get("/", auth=("admin", "s3cret")).status_code == 200
        # Health checks stay open for the platform's probes.
        assert client.get("/healthz").status_code == 200
