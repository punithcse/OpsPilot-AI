"""Agent 5 - Cookbook Agent.
Turns the analysis into an actionable, phase-by-phase checklist (the incident
"cookbook") that an on-call engineer can follow and export as Markdown."""
from __future__ import annotations

import time

from pydantic import BaseModel, Field

from agents.base import clip, trace_entry
from llm.client import call_json
from orchestration.state import IncidentState

AGENT = "Cookbook Agent"
PHASES = ["Triage", "Mitigate", "Fix", "Verify", "Prevent"]


class Phase(BaseModel):
    name: str = Field(description="One of: Triage, Mitigate, Fix, Verify, Prevent")
    steps: list[str]


class Cookbook(BaseModel):
    title: str
    phases: list[Phase]
    communication_note: str = Field(description="One-line status update for stakeholders")


def _prompt(state: IncidentState) -> str:
    rc, plan = state["root_cause"], state["remediation"]
    recs = "\n".join(f"- [{r['priority']}] {r['title']}: {clip(r['action'], 200)}" for r in plan["recommendations"])
    return f"""<role>You are the Cookbook Agent. Write a crisp checklist an on-call engineer follows step by step.</role>
<incident>{state['triage']['incident_title']} (severity {state['triage']['severity']})</incident>
<root_cause>{rc['root_cause']}</root_cause>
<recommendations>
{recs}
</recommendations>
<verification>{plan['verification_steps']}</verification>
<rules>Use exactly these phases in order: {', '.join(PHASES)}. 2-4 short imperative steps per phase.</rules>"""


def _heuristic(state: IncidentState) -> dict:
    rc, plan, triage = state["root_cause"], state["remediation"], state["triage"]
    by_prio = lambda p: [r["title"] + ": " + r["action"] for r in plan["recommendations"] if r["priority"] == p]  # noqa: E731
    phases = [
        {"name": "Triage", "steps": [
            f"Declare a {triage['severity']} incident and assign an incident commander",
            f"Confirm impact on: {', '.join(triage.get('affected_services') or ['affected services'])}",
            f"Review the evidence lines for: {rc['category_label']}",
        ]},
        {"name": "Mitigate", "steps": by_prio("immediate") or ["Apply the safest immediate mitigation"]},
        {"name": "Fix", "steps": by_prio("short-term") or ["Fix the underlying cause"]},
        {"name": "Verify", "steps": plan["verification_steps"]},
        {"name": "Prevent", "steps": by_prio("long-term") + ["Write a blameless post-incident review"]},
    ]
    return {
        "title": f"Runbook: {triage['incident_title']}",
        "phases": phases,
        "communication_note": f"Investigating {triage['severity']} incident: {rc['category_label']}. Mitigation in progress.",
    }


def to_markdown(cookbook: dict, state: IncidentState) -> str:
    rc = state["root_cause"]
    lines = [f"# {cookbook['title']}", "",
             f"**Severity:** {state['triage']['severity']}  ", f"**Root cause:** {rc['root_cause']}  ",
             f"**Confidence:** {rc['confidence']:.0%}", ""]
    for phase in cookbook["phases"]:
        lines.append(f"## {phase['name']}")
        lines.extend(f"- [ ] {step}" for step in phase["steps"])
        lines.append("")
    lines += ["## Stakeholder update", cookbook["communication_note"], ""]
    return "\n".join(lines)


def cookbook_agent(state: IncidentState) -> dict:
    started = time.perf_counter()
    result = call_json(agent=AGENT, tier="fast", prompt=_prompt(state), schema=Cookbook,
                       max_tokens=1200, overrides=state.get("overrides"))
    cookbook = result.data.model_dump() if result else _heuristic(state)
    cookbook["markdown"] = to_markdown(cookbook, state)
    steps = sum(len(p["steps"]) for p in cookbook["phases"])
    return {"cookbook": cookbook,
            "trace": [trace_entry(AGENT, started, f"{len(cookbook['phases'])} phases, {steps} checklist steps", result)]}
