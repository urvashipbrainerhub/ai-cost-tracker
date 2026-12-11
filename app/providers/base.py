from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class DailyCost:
    day: date
    model: str
    amount_usd: Decimal


class CostProvider(Protocol):
    name: str

    def fetch_daily_costs(self, start: date, end: date) -> list[DailyCost]:
        """Return cost per model per UTC day, for start..end inclusive."""
        ...
