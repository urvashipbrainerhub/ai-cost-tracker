"""Settings are read from environment variables (12-factor style).

Locally they come from .env via docker compose; on Azure they are set on the
Container App by Terraform (secrets are stored as Container App secrets).
"""

import os
from dataclasses import dataclass


def _optional(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def _optional_float(name: str) -> float | None:
    value = _optional(name)
    return float(value) if value is not None else None


@dataclass(frozen=True)
class Settings:
    database_url: str
    cost_provider: str
    anthropic_admin_key: str | None
    daily_budget_usd: float | None
    slack_webhook_url: str | None
    sync_days: int
    dashboard_username: str | None
    dashboard_password: str | None


def get_settings() -> Settings:
    # The cost API accepts at most 31 days per request; 30 keeps us inside it.
    sync_days = min(max(int(os.environ.get("SYNC_DAYS", "7")), 1), 30)
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "sqlite:///./data.db"),
        cost_provider=os.environ.get("COST_PROVIDER", "mock").strip().lower(),
        anthropic_admin_key=_optional("ANTHROPIC_ADMIN_KEY"),
        daily_budget_usd=_optional_float("DAILY_BUDGET_USD"),
        slack_webhook_url=_optional("SLACK_WEBHOOK_URL"),
        sync_days=sync_days,
        dashboard_username=_optional("DASHBOARD_USERNAME"),
        dashboard_password=_optional("DASHBOARD_PASSWORD"),
    )
