import pytest

from app import db


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Every test gets its own SQLite file and a clean set of settings."""
    for name in (
        "ANTHROPIC_ADMIN_KEY",
        "DAILY_BUDGET_USD",
        "SLACK_WEBHOOK_URL",
        "DASHBOARD_USERNAME",
        "DASHBOARD_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("COST_PROVIDER", "mock")
    db.reset_engine()
    db.init_db()
    yield
    db.reset_engine()
