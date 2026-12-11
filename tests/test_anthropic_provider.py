from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.providers.anthropic_provider import AnthropicCostProvider


def row(starting_at: str, model: str | None, cents: str):
    return SimpleNamespace(
        starting_at=starting_at,
        group=SimpleNamespace(model=model),
        cost=SimpleNamespace(amount=cents, currency="USD"),
    )


class FakeClient:
    """Stands in for anthropic.Anthropic; records the request it receives."""

    def __init__(self, rows):
        self.calls = []
        cost = SimpleNamespace(list=self._list)
        self._rows = rows
        self.beta = SimpleNamespace(
            organization=SimpleNamespace(analytics=SimpleNamespace(cost=cost))
        )

    def _list(self, **kwargs):
        self.calls.append(kwargs)
        return iter(self._rows)


def test_hourly_rows_in_cents_become_daily_usd():
    client = FakeClient(
        [
            row("2026-12-01T00:00:00Z", "claude-opus-5-5", "150.5"),
            row("2026-12-01T13:00:00Z", "claude-opus-5-5", "49.5"),
            row("2026-12-02T09:00:00Z", "claude-opus-5-5", "1000"),
            row("2026-12-02T09:00:00Z", None, "1"),
        ]
    )
    provider = AnthropicCostProvider("sk-ant-admin-test", client=client)

    costs = provider.fetch_daily_costs(date(2026, 12, 1), date(2026, 12, 2))

    by_key = {(c.day, c.model): c.amount_usd for c in costs}
    assert by_key[(date(2026, 12, 1), "claude-opus-5-5")] == Decimal("2.000000")
    assert by_key[(date(2026, 12, 2), "claude-opus-5-5")] == Decimal("10.000000")
    assert by_key[(date(2026, 12, 2), "unknown")] == Decimal("0.010000")


def test_request_uses_hourly_buckets_grouped_by_model():
    client = FakeClient([])
    AnthropicCostProvider("sk-ant-admin-test", client=client).fetch_daily_costs(
        date(2026, 12, 1), date(2026, 12, 2)
    )
    call = client.calls[0]
    assert call["starting_at"] == "2026-12-01T00:00:00Z"
    assert call["time_bucket_width"] == "1h"
    assert call["group_by"] == ["model"]
