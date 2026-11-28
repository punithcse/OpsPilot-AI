"""Shared LangGraph state passed between agents. Each agent reads what it needs
and writes only its own keys; `trace` is append-only (reducer = list concat)."""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class IncidentState(TypedDict, total=False):
    # input
    incident_id: str
    filename: str
    raw_log: str              # already redacted
    redaction: dict           # {"total": int, "by_type": {...}}
    overrides: dict           # optional model overrides from the UI

    # agent outputs
    summary: dict             # deterministic parse/classify summary
    triage: dict              # Log Intelligence Agent
    root_cause: dict          # Root Cause Agent
    knowledge: dict           # Knowledge Agent (RAG + incident memory)
    remediation: dict         # Remediation Agent
    cookbook: dict            # Cookbook Agent
    jira_draft: dict          # Jira Agent (prepared ticket)
    slack_draft: dict         # Notification Agent (prepared message)

    # human-in-the-loop + execution
    approval: dict            # {"jira": bool, "slack": bool}
    jira_result: dict
    slack_result: dict

    status: str
    trace: Annotated[list[dict[str, Any]], operator.add]
