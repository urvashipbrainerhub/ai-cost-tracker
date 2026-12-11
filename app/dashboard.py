"""Builds the numbers the dashboard and the JSON API show."""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CostRecord

# The chart palette has 8 categorical colors; more models fold into "Other".
MAX_SERIES = 8
OTHER = "Other"


def build_dashboard_data(
    session: Session, today: date, days: int = 30, budget: float | None = None
) -> dict:
    start = today - timedelta(days=days - 1)
    rows = session.execute(
        select(CostRecord.model, CostRecord.day, func.sum(CostRecord.amount_usd))
        .where(CostRecord.day >= start, CostRecord.day <= today)
        .group_by(CostRecord.model, CostRecord.day)
    ).all()

    labels = [start + timedelta(days=i) for i in range(days)]
    by_model: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
    for model, day, amount in rows:
        by_model[model][day] += float(amount)

    totals = {model: sum(per_day.values()) for model, per_day in by_model.items()}
    if len(by_model) > MAX_SERIES:
        keep = set(sorted(totals, key=totals.get, reverse=True)[: MAX_SERIES - 1])
        folded: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
        for model, per_day in by_model.items():
            target = model if model in keep else OTHER
            for day, amount in per_day.items():
                folded[target][day] += amount
        by_model = folded

    # Colors follow the model name (alphabetical slot), never its rank.
    names = sorted(m for m in by_model if m != OTHER) + ([OTHER] if OTHER in by_model else [])
    series = [
        {"model": name, "values": [round(by_model[name].get(d, 0.0), 4) for d in labels]}
        for name in names
    ]
    daily_totals = [round(sum(s["values"][i] for s in series), 4) for i in range(days)]

    return {
        "start": start.isoformat(),
        "end": today.isoformat(),
        "labels": [d.isoformat() for d in labels],
        "series": series,
        "daily_totals": daily_totals,
        "kpis": {
            "today": daily_totals[-1] if daily_totals else 0.0,
            "last_7_days": round(sum(daily_totals[-7:]), 2),
            "last_30_days": round(sum(daily_totals[-30:]), 2),
            "daily_budget": budget,
        },
    }
