"""Reads cost from Anthropic's Usage and Cost Analytics API (beta).

Needs an Admin API key (sk-ant-admin...), created by an org admin in the
Claude Console. Regular API keys are rejected by this endpoint.

Notes on the API (GET /v1/organizations/analytics/cost):
- `amount` is a decimal string in cents, after discounts, before credits.
- With `time_bucket_width`, `ending_at` is required and both ends round down
  to a UTC bucket boundary. Hourly buckets let us include today's partial
  spend; daily buckets would stop at the last UTC midnight.
- Data typically lands within ~4 hours, up to 24 hours.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import anthropic

from app.providers.base import DailyCost

_SIX_PLACES = Decimal("0.000001")


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


class AnthropicCostProvider:
    name = "anthropic"

    def __init__(self, admin_key: str, client: anthropic.Anthropic | None = None):
        self._client = client or anthropic.Anthropic(api_key=admin_key)

    def fetch_daily_costs(self, start: date, end: date) -> list[DailyCost]:
        starting_at = datetime.combine(start, time.min, tzinfo=UTC)
        end_of_range = datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)
        ending_at = min(end_of_range, datetime.now(UTC))

        # The SDK fetches further pages as we iterate.
        rows = self._client.beta.organization.analytics.cost.list(
            starting_at=_iso(starting_at),
            ending_at=_iso(ending_at),
            time_bucket_width="1h",
            group_by=["model"],
            limit=1000,
        )

        totals: dict[tuple[date, str], Decimal] = defaultdict(Decimal)
        for row in rows:
            day = _as_datetime(row.starting_at).date()
            model = row.group.model or "unknown"
            totals[(day, model)] += Decimal(str(row.cost.amount)) / 100

        return [
            DailyCost(day=day, model=model, amount_usd=amount.quantize(_SIX_PLACES))
            for (day, model), amount in sorted(totals.items())
        ]
