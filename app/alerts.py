import logging

import httpx

log = logging.getLogger(__name__)


def send_slack(webhook_url: str | None, text: str) -> None:
    """Post a message to a Slack incoming webhook; log it if none is set."""
    if not webhook_url:
        log.warning("ALERT (no SLACK_WEBHOOK_URL set): %s", text)
        return
    response = httpx.post(webhook_url, json={"text": text}, timeout=10)
    response.raise_for_status()
