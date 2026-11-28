"""Agent 7 - Notification Agent.
Prepares a Slack Block Kit incident alert (before approval) and sends it only
after a human approves it, including the Jira link when a ticket was created.

Layout: a header + one-line context and summary on top, then a severity-coloured
card with the key facts, root cause, evidence, immediate actions and the approval trail.
All text taken from logs or the LLM is escaped, so a log line such as "<!channel>"
can never ping a whole channel or inject a link."""
from __future__ import annotations

import time

from agents.base import clip, trace_entry
from integrations import slack
from orchestration.state import IncidentState

AGENT = "Notification Agent"
EMOJI = {"P1": ":red_circle:", "P2": ":large_orange_circle:", "P3": ":large_yellow_circle:", "P4": ":white_circle:"}
SEVERITY_NAME = {"P1": "Critical", "P2": "High", "P3": "Medium", "P4": "Low"}
COLOR = {"P1": "#E01E5A", "P2": "#F2952F", "P3": "#ECB22E", "P4": "#9AA4B2"}


def esc(text) -> str:
    """Escape Slack mrkdwn control characters (&, <, >) in untrusted text."""
    return str(text if text is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _hhmm(ts: str | None) -> str:
    return ts[11:16] if ts and len(ts) >= 16 else "?"


def _confidence_bar(conf: float) -> str:
    filled = max(0, min(5, round(conf * 5)))
    return "▰" * filled + "▱" * (5 - filled)


def build_payload(state: IncidentState, jira_result: dict | None = None) -> dict:
    t, rc, plan, s = state["triage"], state["root_cause"], state["remediation"], state["summary"]
    sev = t.get("severity", "P3")
    lc = s.get("level_counts", {})
    errors = lc.get("CRITICAL", 0) + lc.get("ERROR", 0)
    tr = s.get("time_range") or {}
    services = ", ".join(t.get("affected_services") or []) or "unknown"
    created = bool(jira_result and jira_result.get("status") == "created")
    conf = float(rc.get("confidence") or 0)

    order = {"immediate": 0, "short-term": 1, "long-term": 2}
    recs = sorted(plan.get("recommendations") or [], key=lambda r: order.get(r.get("priority"), 3))[:3]
    evidence = sorted(rc.get("evidence") or [], key=lambda e: e.get("line", 0))[:3]

    title = f"{EMOJI.get(sev, '')} {sev} · {t['incident_title']}"
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": clip(title, 148), "emoji": True}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": clip(
            f"*{esc(state.get('incident_id', ''))}*  ·  {_hhmm(tr.get('start'))}–{_hhmm(tr.get('end'))}  ·  "
            f"{esc(services)}  ·  detected by OpsPilot AI", 2900)}]},
        {"type": "section", "text": {"type": "mrkdwn", "text": esc(clip(t.get("summary", ""), 2800))}},
    ]

    card = [
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Severity*\n{sev} · {SEVERITY_NAME.get(sev, '')}"},
            {"type": "mrkdwn", "text": f"*Status*\n{'Ticket raised' if created else 'Investigating'}"},
            {"type": "mrkdwn", "text": f"*Root cause*\n{esc(rc.get('category_label', '-'))}"},
            {"type": "mrkdwn", "text": f"*Confidence*\n{_confidence_bar(conf)}  {conf:.0%}"},
            {"type": "mrkdwn", "text": f"*Errors*\n{errors:,} in {s.get('total_lines', 0):,} log events"},
            {"type": "mrkdwn", "text": f"*Impact*\n{esc(clip(t.get('business_impact') or '-', 140))}"},
        ]},
        {"type": "section", "text": {"type": "mrkdwn", "text": "*Probable root cause*\n>" + esc(clip(rc.get("root_cause", "-"), 600))}},
    ]
    if evidence:
        lines = "\n".join(f"L{e.get('line')}  {esc(clip(e.get('log', ''), 150))}" for e in evidence)
        card.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Key evidence*\n```{lines}```"}})
    if recs:
        card.append({"type": "section", "text": {"type": "mrkdwn", "text": "*Do now*\n" + "\n".join(
            f"{i}. {esc(clip(r['title'], 150))}" for i, r in enumerate(recs, 1))}})
    if created:
        card.append({"type": "section", "text": {"type": "mrkdwn",
                     "text": f":ticket: *Jira ticket:* <{jira_result['url']}|{esc(jira_result['key'])}>  ·  full analysis, evidence and runbook inside"}})
    card.append({"type": "divider"})
    approval = state.get("approval") or {}
    trail = (f":white_check_mark: Approved by {esc(approval.get('by', 'on-call engineer'))} at {_hhmm(approval.get('at'))}"
             if approval else ":hourglass_flowing_sand: Draft, waiting for human approval")
    card.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
                 f"{trail}  ·  AI-generated analysis, verify before acting  ·  OpsPilot AI"}]})

    # The legacy attachment wrapper is what gives the message its coloured severity bar.
    return {"text": clip(f"[{sev}] {t['incident_title']}", 300), "blocks": blocks,
            "attachments": [{"color": COLOR.get(sev, "#9AA4B2"), "blocks": card}]}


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
