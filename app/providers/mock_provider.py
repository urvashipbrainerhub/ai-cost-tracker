"""Deterministic fake data, so the app runs without any API key."""

import random
from datetime import date, timedelta
from decimal import Decimal

from app.providers.base import DailyCost

# (model, typical daily cost in USD)
_MODELS = [
    ("claude-opus-5-5", 6.0),
    ("claude-sonnet-5-5", 3.0),
    ("claude-haiku-5-5", 0.4),
]


class MockCostProvider:
    name = "mock"

    def fetch_daily_costs(self, start: date, end: date) -> list[DailyCost]:
        results = []
        day = start
        while day <= end:
            for model, typical in _MODELS:
                rng = random.Random(f"{day.isoformat()}:{model}")  # noqa: S311 (fake data)
                amount = Decimal(str(round(typical * rng.uniform(0.5, 1.6), 6)))
                results.append(DailyCost(day=day, model=model, amount_usd=amount))
            day += timedelta(days=1)
        return results
