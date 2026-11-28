"""Agent 4 - Remediation Agent.
Combines the root cause with retrieved runbooks to produce prioritised,
evidence-backed fixes. Commands are SUGGESTIONS for a human - never executed."""
from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, Field

from agents.base import clip, trace_entry
from agents.playbook import playbook_for
from llm.client import call_json
from orchestration.state import IncidentState

AGENT = "Remediation Agent"


class Recommendation(BaseModel):
    title: str
    action: str = Field(description="What to do, concretely")
    rationale: str = Field(description="Why this fixes or mitigates the root cause, referencing evidence")
    commands: list[str] = Field(default_factory=list, description="Suggested diagnostic/fix commands for a human to run")
    risk: Literal["low", "medium", "high"]
    priority: Literal["immediate", "short-term", "long-term"]
    source: str = Field(description="Runbook file name used, or 'general SRE practice'")


class RemediationPlan(BaseModel):
    recommendations: list[Recommendation] = Field(description="3-5 recommendations, most urgent first")
    rollback_plan: str
    verification_steps: list[str]


def _prompt(state: IncidentState) -> str:
    rc = state["root_cause"]
    ev = "\n".join(f"- L{e['line']}: {clip(e['log'], 200)}" for e in rc["evidence"])
    docs = "\n\n".join(
        f'<runbook source="{d["source"]}" title="{d["title"]}">\n{clip(d["text"], 700)}\n</runbook>'
        for d in state["knowledge"]["documents"]
    )
    return f"""<role>You are the Remediation Agent, an experienced SRE writing the fix plan.</role>
<root_cause category="{rc['category']}" confidence="{rc['confidence']}">{rc['root_cause']}</root_cause>
<reasoning>{clip(rc['reasoning'], 800)}</reasoning>
<evidence>
{ev or '- (no verified evidence lines)'}
</evidence>
<affected_services>{state['triage'].get('affected_services')}</affected_services>
<retrieved_runbooks>
{docs or '(none retrieved)'}
</retrieved_runbooks>
<rules>
- Prefer steps from the retrieved runbooks and cite the runbook file in `source`.
- Order: stop the bleeding (immediate) -> fix the cause (short-term) -> prevent recurrence (long-term).
- Commands are suggestions for a human operator; mark anything destructive as high risk.
- Never invent hostnames or credentials; use placeholders like <service> or <namespace>.
- Be concise: action and rationale max 30 words each, max 2 commands per recommendation, max 3 verification steps.
</rules>"""


def _heuristic(state: IncidentState) -> dict:
    rc = state["root_cause"]
    pb = playbook_for(rc["category"])
    docs = state["knowledge"]["documents"]
    source = docs[0]["source"] if docs else "OpsPilot built-in playbook"
    recs = [
        {"title": t, "action": a, "rationale": f"Addresses: {pb['label'].lower()}.", "commands": cmds,
         "risk": risk, "priority": prio, "source": source}
        for t, a, cmds, risk, prio in pb["fixes"]
    ]
    return {
        "recommendations": recs,
        "rollback_plan": "If the incident started after a deployment, roll back to the previous release and confirm error rates drop.",
        "verification_steps": [
            "Error rate returns to the pre-incident baseline for 15 minutes",
            "No new occurrences of the primary error signature",
            "Latency p95/p99 back within SLO",
        ],
    }


def remediation_agent(state: IncidentState) -> dict:
    started = time.perf_counter()
    result = call_json(agent=AGENT, tier="reasoning", prompt=_prompt(state), schema=RemediationPlan,
                       max_tokens=2500, overrides=state.get("overrides"))
    plan = result.data.model_dump() if result else _heuristic(state)
    immediate = sum(1 for r in plan["recommendations"] if r["priority"] == "immediate")
    detail = f"{len(plan['recommendations'])} recommendations ({immediate} immediate)"
    return {"remediation": plan, "trace": [trace_entry(AGENT, started, detail, result)]}
