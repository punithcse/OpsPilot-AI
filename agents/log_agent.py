"""Agent 1 - Log Intelligence Agent.
Deterministically parses, classifies and groups the log, then uses the FAST model
to triage: incident title, severity, affected services, business impact."""
from __future__ import annotations

import re
import time
from typing import Literal

from pydantic import BaseModel, Field

from agents.base import clip, trace_entry
from agents.playbook import playbook_for
from ingestion.classifier import pick_primary_category, summarize
from ingestion.log_parser import parse_logs
from llm.client import call_json
from orchestration.state import IncidentState

AGENT = "Log Intelligence Agent"
CUSTOMER_FACING = re.compile(r"gateway|checkout|payment|order|cart|frontend|web|user|auth|login", re.I)


class Triage(BaseModel):
    incident_title: str = Field(description="Short incident title, max 12 words")
    summary: str = Field(description="2-3 sentence plain-English summary of what is happening")
    severity: Literal["P1", "P2", "P3", "P4"]
    affected_services: list[str]
    key_signals: list[str] = Field(description="Up to 5 most important signals in the logs")
    business_impact: str


def _heuristic_triage(summary: dict) -> dict:
    lc = summary["level_counts"]
    errors = lc["CRITICAL"] + lc["ERROR"]
    services = list(summary["services"].keys())[:5]
    # problem events hitting customer-facing services decide whether this is an outage
    customer_events = sum(n for svc, n in summary["services"].items() if CUSTOMER_FACING.search(svc))
    if lc["CRITICAL"] > 0 or (errors >= 50 and customer_events >= 20):
        severity = "P1"
    elif errors >= 10 or customer_events >= 5:
        severity = "P2"
    elif errors > 0:
        severity = "P3"
    else:
        severity = "P4"
    primary = pick_primary_category(summary)
    label = playbook_for(primary)["label"]
    top = summary["signatures"][:5]
    return {
        "incident_title": f"{label} affecting {services[0] if services else 'unknown service'}",
        "summary": (
            f"{errors} errors and {lc['WARN']} warnings across {len(services)} service(s) between "
            f"{summary['time_range']['start']} and {summary['time_range']['end']}. "
            f"Most frequent problem: {clip(top[0]['signature'], 120) if top else 'n/a'}."
        ),
        "severity": severity,
        "affected_services": services,
        "key_signals": [f"{s['count']}x {clip(s['signature'], 100)}" for s in top],
        "business_impact": "Customer-facing requests are failing." if severity in ("P1", "P2") else "Limited impact so far.",
    }


def _prompt(summary: dict) -> str:
    sigs = "\n".join(
        f"- [{s['level']}] [{s['category']}] x{s['count']} services={s['services']} first={s['first_seen']}: {clip(s['sample'], 220)}"
        for s in summary["signatures"][:8]
    )
    cats = "\n".join(
        f"- {c['category']}: {c['count']} events ({c['error_count']} errors), first seen {c['first_seen']}"
        for c in summary["categories"]
    )
    return f"""<role>You are the Log Intelligence Agent. Triage this incident for an on-call SRE.</role>
<log_statistics>
total_lines={summary['total_lines']} levels={summary['level_counts']} error_rate={summary['error_rate']}
time_range={summary['time_range']} services_with_problems={summary['services']}
</log_statistics>
<categories_in_order_of_volume>
{cats}
</categories_in_order_of_volume>
<top_error_signatures>
{sigs}
</top_error_signatures>
<severity_scale>
P1 = customer-facing outage or revenue loss; P2 = major degradation of a key service;
P3 = partial / minor impact; P4 = no user impact.
</severity_scale>
<task>Write an incident title, a short summary, the severity, affected services,
up to 5 key signals and the likely business impact. Keep every field short (summary max 50 words).</task>"""


def log_intelligence_agent(state: IncidentState) -> dict:
    started = time.perf_counter()
    entries = parse_logs(state["raw_log"])
    summary = summarize(entries)

    if summary["problem_count"] == 0:
        triage = {
            "incident_title": "No incident detected",
            "summary": f"Analysed {summary['total_lines']} log lines: no warnings or errors found.",
            "severity": "P4", "affected_services": [], "key_signals": [],
            "business_impact": "None", "is_incident": False,
        }
        return {
            "summary": summary, "triage": triage, "status": "healthy",
            "trace": [trace_entry(AGENT, started, f"Parsed {len(entries)} lines - no problems found", mode="deterministic")],
        }

    result = call_json(agent=AGENT, tier="fast", prompt=_prompt(summary), schema=Triage,
                       max_tokens=1000, overrides=state.get("overrides"))
    triage = result.data.model_dump() if result else _heuristic_triage(summary)
    triage["is_incident"] = True
    lc = summary["level_counts"]
    detail = (f"Parsed {summary['total_lines']} lines -> {lc['CRITICAL'] + lc['ERROR']} errors, {lc['WARN']} warnings, "
              f"{summary['unique_signatures']} unique signatures. Severity {triage['severity']}")
    return {"summary": summary, "triage": triage, "status": "analysing",
            "trace": [trace_entry(AGENT, started, detail, result)]}
