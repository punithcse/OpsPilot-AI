"""Agent 7 - Notification Agent.
Prepares a Slack Block Kit incident alert (before approval) and sends it only
after a human approves it, including the Jira link when a ticket was created."""
from __future__ import annotations

import time

from agents.base import clip, trace_entry
from integrations import slack
from orchestration.state import IncidentState

AGENT = "Notification Agent"
EMOJI = {"P1": ":red_circle:", "P2": ":large_orange_circle:", "P3": ":large_yellow_circle:", "P4": ":white_circle:"}


def build_payload(state: IncidentState, jira_result: dict | None = None) -> dict:
    t, rc, plan = state["triage"], state["root_cause"], state["remediation"]
    immediate = [r for r in plan["recommendations"] if r["priority"] == "immediate"][:3] or plan["recommendations"][:3]
    title = f"{EMOJI.get(t['severity'], '')} [{t['severity']}] {t['incident_title']}"
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": clip(title, 148)}},
        {"type": "section", "text": {"type": "mrkdwn", "text": clip(t["summary"], 2900)}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Root cause*\n{clip(rc['root_cause'], 900)}"},
            {"type": "mrkdwn", "text": f"*Confidence*\n{rc['confidence']:.0%}"},
            {"type": "mrkdwn", "text": f"*Services*\n{', '.join(t.get('affected_services') or ['-'])}"},
            {"type": "mrkdwn", "text": f"*Category*\n{rc['category_label']}"},
        ]},
        {"type": "section", "text": {"type": "mrkdwn", "text": "*Immediate actions*\n" + "\n".join(
            f"- {clip(r['title'], 150)}" for r in immediate)}},
    ]
    if jira_result and jira_result.get("status") == "created":
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Jira:* <{jira_result['url']}|{jira_result['key']}>"}})
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "Sent by OpsPilot AI after human approval"}]})
    return {"text": clip(title, 300), "blocks": blocks}


def notification_agent(state: IncidentState) -> dict:
    started = time.perf_counter()
    payload = build_payload(state)
    return {"slack_draft": payload,
            "trace": [trace_entry(AGENT, started, "Prepared Slack incident alert - awaiting approval", mode="deterministic")]}


def send_alert(state: IncidentState, jira_result: dict | None) -> tuple[dict, dict]:
    started = time.perf_counter()
    result = slack.send_message(build_payload(state, jira_result))
    status = {"sent": "completed", "skipped": "skipped"}.get(result["status"], "failed")
    detail = "Slack alert sent" if result["status"] == "sent" else result.get("reason", "error")
    return result, trace_entry(AGENT, started, detail, mode="integration", status=status)
