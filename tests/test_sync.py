from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.config import get_settings
from app.db import session_scope
from app.models import CostRecord
from app.providers.base import DailyCost
from app.providers.mock_provider import MockCostProvider
from app.sync import check_budget_alert, sync_costs

TODAY = date(2026, 12, 10)


class FixedProvider:
    name = "fixed"

    def __init__(self, amount: str):
        self.amount = Decimal(amount)

    def fetch_daily_costs(self, start, end):
        return [DailyCost(day=end, model="claude-opus-5-5", amount_usd=self.amount)]


def count_rows() -> int:
    with session_scope() as session:
        return session.scalar(select(func.count()).select_from(CostRecord))


def test_sync_stores_one_row_per_model_per_day():
    with session_scope() as session:
        stored = sync_costs(session, MockCostProvider(), TODAY - timedelta(days=6), TODAY)
    assert stored == 7 * 3
    assert count_rows() == 21


def test_sync_is_idempotent():
    for _ in range(2):
        with session_scope() as session:
            sync_costs(session, MockCostProvider(), TODAY - timedelta(days=6), TODAY)
    assert count_rows() == 21


def test_budget_alert_fires_once_per_day(monkeypatch):
    monkeypatch.setenv("DAILY_BUDGET_USD", "5")
    sent: list[str] = []
    with session_scope() as session:
        sync_costs(session, FixedProvider("12.50"), TODAY, TODAY)
    for _ in range(2):
        with session_scope() as session:
            check_budget_alert(session, get_settings(), TODAY, sent.append)
    assert len(sent) == 1
    assert "$12.50" in sent[0]


def test_no_alert_under_budget(monkeypatch):
    monkeypatch.setenv("DAILY_BUDGET_USD", "20")
    sent: list[str] = []
    with session_scope() as session:
        sync_costs(session, FixedProvider("12.50"), TODAY, TODAY)
        assert not check_budget_alert(session, get_settings(), TODAY, sent.append)
    assert sent == []
