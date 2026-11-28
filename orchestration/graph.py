"""LangGraph orchestration of the OpsPilot agents.

    START
      -> log_intelligence ──(no problems)──────────────────────────────┐
      -> root_cause -> knowledge -> remediation -> cookbook             │
      -> [jira_agent ‖ notification_agent]   (parallel fan-out/fan-in)  │
      -> human_approval  (LangGraph interrupt: waits for a person)      │
      ──(nothing approved)──────────────────────────────────────────────┤
      -> dispatch  (create Jira ticket, then send Slack alert)          │
      -> finalize <─────────────────────────────────────────────────────┘
      -> END

Logs are redacted by the Security Guard *before* they enter the graph, so no
secret or personal data ever reaches state, the LLM, Jira or Slack."""
from __future__ import annotations

import time
import uuid
from datetime import datetime

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from agents.base import trace_entry
from agents.cookbook_agent import cookbook_agent
from agents.jira_agent import create_ticket, jira_agent
from agents.knowledge_agent import knowledge_agent
from agents.log_agent import log_intelligence_agent
from agents.notification_agent import notification_agent, send_alert
from agents.remediation_agent import remediation_agent
from agents.root_cause_agent import root_cause_agent
from orchestration.state import IncidentState
from security.redactor import redact
from storage import history

try:
    from langgraph.checkpoint.memory import InMemorySaver
except ImportError:  # older langgraph
    from langgraph.checkpoint.memory import MemorySaver as InMemorySaver


# ---------------------------------------------------------------- helpers
def total_cost(state: IncidentState) -> float:
    return round(sum(t.get("cost_usd", 0.0) for t in state.get("trace", [])), 6)


def total_tokens(state: IncidentState) -> int:
    return sum(t.get("input_tokens", 0) + t.get("output_tokens", 0) for t in state.get("trace", []))


def _save(state: IncidentState, status: str) -> None:
    rc = state.get("root_cause") or {}
    triage = state.get("triage") or {}
    jira_result = state.get("jira_result") or {}
    report = {k: state.get(k) for k in ("filename", "summary", "triage", "root_cause", "knowledge", "remediation",
                                         "cookbook", "jira_draft", "slack_draft", "approval", "jira_result",
                                         "slack_result", "redaction", "trace")}
    report["status"] = status
    history.save_incident({
        "id": state["incident_id"],
        "filename": state.get("filename"),
        "title": triage.get("incident_title"),
        "severity": triage.get("severity"),
        "category": rc.get("category", "none"),
        "root_cause": rc.get("root_cause", triage.get("summary")),
        "confidence": rc.get("confidence"),
        "jira_key": jira_result.get("key"),
        "jira_url": jira_result.get("url"),
        "slack_sent": (state.get("slack_result") or {}).get("status") == "sent",
        "cost_usd": total_cost(state),
        "report": report,
    })


# ---------------------------------------------------------------- nodes
def human_approval(state: IncidentState) -> dict:
    """Pause the graph until a human approves (or declines) external actions."""
    _save(state, "awaiting_approval")  # idempotent upsert: the node re-runs on resume
    decision = interrupt({
        "question": "Approve external actions for this incident?",
        "jira_draft": state["jira_draft"],
        "slack_draft": state["slack_draft"],
    }) or {}
    approval = {"jira": bool(decision.get("jira")), "slack": bool(decision.get("slack")),
                "by": decision.get("by", "on-call engineer"), "at": datetime.now().isoformat(timespec="seconds")}
    chosen = [name for name in ("jira", "slack") if approval[name]]
    return {
        "approval": approval,
        "status": "approved" if chosen else "actions_declined",
        "trace": [trace_entry("Human Approval Gate", time.perf_counter(),
                              f"Approved: {', '.join(chosen) or 'none'}", mode="human-in-the-loop")],
    }


def dispatch(state: IncidentState) -> dict:
    approval = state.get("approval") or {}
    out: dict = {"trace": []}
    jira_result = None
    if approval.get("jira"):
        jira_result, entry = create_ticket(state)
        out["jira_result"] = jira_result
        out["trace"].append(entry)
    if approval.get("slack"):
        slack_result, entry = send_alert(state, jira_result)
        out["slack_result"] = slack_result
        out["trace"].append(entry)
    return out


def finalize(state: IncidentState) -> dict:
    status = "healthy" if state.get("status") == "healthy" else "completed"
    _save(state, status)
    return {"status": status}


def route_after_triage(state: IncidentState) -> str:
    return "root_cause" if state["triage"].get("is_incident") else "finalize"


def route_after_approval(state: IncidentState) -> str:
    approval = state.get("approval") or {}
    return "dispatch" if approval.get("jira") or approval.get("slack") else "finalize"


# ---------------------------------------------------------------- graph
AGENT_NODES = {
    "log_intelligence": "Log Intelligence Agent",
    "root_cause": "Root Cause Agent",
    "knowledge": "Knowledge Agent",
    "remediation": "Remediation Agent",
    "cookbook": "Cookbook Agent",
    "jira_agent": "Jira Agent",
    "notification_agent": "Notification Agent",
    "human_approval": "Human Approval Gate",
    "dispatch": "Action Dispatcher",
    "finalize": "Finalize",
}


def build_graph(checkpointer=None):
    g = StateGraph(IncidentState)
    g.add_node("log_intelligence", log_intelligence_agent)
    g.add_node("root_cause", root_cause_agent)
    g.add_node("knowledge", knowledge_agent)
    g.add_node("remediation", remediation_agent)
    g.add_node("cookbook", cookbook_agent)
    g.add_node("jira_agent", jira_agent)
    g.add_node("notification_agent", notification_agent)
    g.add_node("human_approval", human_approval)
    g.add_node("dispatch", dispatch)
    g.add_node("finalize", finalize)

    g.add_edge(START, "log_intelligence")
    g.add_conditional_edges("log_intelligence", route_after_triage, ["root_cause", "finalize"])
    g.add_edge("root_cause", "knowledge")
    g.add_edge("knowledge", "remediation")
    g.add_edge("remediation", "cookbook")
    g.add_edge("cookbook", "jira_agent")            # parallel fan-out
    g.add_edge("cookbook", "notification_agent")
    g.add_edge(["jira_agent", "notification_agent"], "human_approval")  # fan-in
    g.add_conditional_edges("human_approval", route_after_approval, ["dispatch", "finalize"])
    g.add_edge("dispatch", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


def prepare_input(raw_text: str, filename: str, overrides: dict | None = None) -> IncidentState:
    """Security Guard: redact secrets/PII before the log enters the agent graph."""
    started = time.perf_counter()
    redacted, report = redact(raw_text)
    detail = f"Redacted {report.total} sensitive value(s)" + (
        f": {', '.join(f'{k}={v}' for k, v in report.by_type.items())}" if report.total else "")
    return {
        "incident_id": f"INC-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4].upper()}",
        "filename": filename,
        "raw_log": redacted,
        "redaction": {"total": report.total, "by_type": report.by_type},
        "overrides": overrides or {},
        "status": "started",
        "trace": [trace_entry("Security Guard", started, detail, mode="deterministic")],
    }


def run_until_approval(graph, raw_text: str, filename: str, overrides: dict | None = None):
    """Convenience runner (tests / evals / CLI). Returns (config, state values)."""
    initial = prepare_input(raw_text, filename, overrides)
    config = {"configurable": {"thread_id": initial["incident_id"]}, "run_name": f"OpsPilot {initial['incident_id']}"}
    graph.invoke(initial, config)
    return config, graph.get_state(config).values


def resume(graph, config: dict, decision: dict) -> dict:
    graph.invoke(Command(resume=decision), config)
    return graph.get_state(config).values


def is_waiting_for_approval(graph, config: dict) -> bool:
    snapshot = graph.get_state(config)
    return bool(snapshot.next) and "human_approval" in snapshot.next
