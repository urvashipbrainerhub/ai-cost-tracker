"""Fetch recent costs from the provider, store them, and send budget alerts.

Run as a one-off job:  python -m app.sync
On Azure this runs on a schedule as a Container Apps Job.
"""

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.alerts import send_slack
from app.config import Settings, get_settings
from app.db import init_db, session_scope
from app.models import AlertLog, CostRecord
from app.providers import CostProvider, get_provider

log = logging.getLogger(__name__)

BUDGET_ALERT = "daily_budget"


def sync_costs(session: Session, provider: CostProvider, start: date, end: date) -> int:
    """Replace the stored costs for start..end with fresh values. Idempotent."""
    costs = provider.fetch_daily_costs(start, end)
    session.execute(
        delete(CostRecord).where(
            CostRecord.provider == provider.name,
            CostRecord.day >= start,
            CostRecord.day <= end,
        )
    )
    session.add_all(
        CostRecord(day=c.day, provider=provider.name, model=c.model, amount_usd=c.amount_usd)
        for c in costs
    )
    return len(costs)


def total_for_day(session: Session, day: date) -> Decimal:
    total = session.scalar(select(func.sum(CostRecord.amount_usd)).where(CostRecord.day == day))
    return Decimal(total or 0)


def check_budget_alert(
    session: Session,
    settings: Settings,
    today: date,
    notify: Callable[[str], None],
) -> bool:
    """Send one alert per day when today's spend passes DAILY_BUDGET_USD."""
    if settings.daily_budget_usd is None:
        return False
    spent = total_for_day(session, today)
    budget = Decimal(str(settings.daily_budget_usd))
    if spent <= budget:
        return False
    already_sent = session.scalar(
        select(AlertLog.id).where(AlertLog.day == today, AlertLog.kind == BUDGET_ALERT)
    )
    if already_sent:
        return False
    notify(
        f":rotating_light: AI spend today is ${spent:.2f}, "
        f"over the daily budget of ${budget:.2f} ({today.isoformat()} UTC)."
    )
    session.add(AlertLog(day=today, kind=BUDGET_ALERT, sent_at=datetime.now(UTC)))
    return True


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    init_db()
    provider = get_provider(settings)
    today = datetime.now(UTC).date()
    start = today - timedelta(days=settings.sync_days - 1)

    with session_scope() as session:
        count = sync_costs(session, provider, start, today)
        log.info("Synced %d cost rows from %s for %s..%s", count, provider.name, start, today)

    with session_scope() as session:
        sent = check_budget_alert(
            session, settings, today, lambda text: send_slack(settings.slack_webhook_url, text)
        )
        if sent:
            log.info("Budget alert sent")


if __name__ == "__main__":
    run()
