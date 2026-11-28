"""Slack incoming-webhook client."""
from __future__ import annotations

import requests

from config import get_settings


def send_message(payload: dict) -> dict:
    s = get_settings()
    if not s.slack_enabled:
        return {"status": "skipped", "reason": "Slack is not configured (SLACK_WEBHOOK_URL)."}
    try:
        resp = requests.post(s.slack_webhook_url, json=payload, timeout=15)
        if resp.status_code != 200:
            return {"status": "error", "reason": f"Slack webhook {resp.status_code}: {resp.text[:200]}"}
        return {"status": "sent"}
    except requests.RequestException as exc:
        return {"status": "error", "reason": f"Slack request failed: {exc}"}
