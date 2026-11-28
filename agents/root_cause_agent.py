"""Agent 2 - Root Cause Agent.
Uses the REASONING model to separate root cause from symptoms using chronology,
then a guardrail verifies every cited evidence line actually exists in the log."""
from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, Field

from agents.base import clip, trace_entry
from agents.playbook import PLAYBOOK, playbook_for
from ingestion.classifier import pick_primary_category
from llm.client import call_json
from orchestration.state import IncidentState

AGENT = "Root Cause Agent"
Category = Literal[tuple(PLAYBOOK.keys())]  # type: ignore[valid-type]


class Evidence(BaseModel):
    line: int = Field(description="Line number exactly as given in <evidence_lines>")
    explanation: str


class Alternative(BaseModel):
    hypothesis: str
    why_less_likely: str


class RootCause(BaseModel):
    root_cause: str = Field(description="One or two sentences naming the most probable root cause")
    category: Category  # type: ignore[valid-type]
    confidence: float = Field(ge=0, le=1)
    reasoning: str = Field(description="Step-by-step chain from first signal to user impact")
    evidence: list[Evidence] = Field(description="3-6 log lines that support the root cause")
    symptoms: list[str] = Field(description="Downstream effects that are NOT the root cause")
    contributing_factors: list[str]
    alternative_hypotheses: list[Alternative]


def _evidence_lines(state: IncidentState, max_lines: int = 25) -> dict[int, str]:
    """Pick a small, representative set of raw lines the model may cite."""
    lines = state["raw_log"].splitlines()
    summary = state["summary"]
    chosen: list[int] = [c["line"] for c in summary.get("change_events", [])]
    for cat in sorted(summary["categories"], key=lambda c: c["first_line"]):
        chosen.append(cat["first_line"])  # first occurrence of every category
    for sig in summary["signatures"]:
        chosen.extend(sig["sample_lines"][:2])
    seen, picked = set(), {}
    for n in chosen:
        if n in seen or not 1 <= n <= len(lines):
            continue
        seen.add(n)
        picked[n] = clip(lines[n - 1], 300)
        if len(picked) >= max_lines:
            break
    return dict(sorted(picked.items()))


def _prompt(state: IncidentState, evidence: dict[int, str]) -> str:
    s, t = state["summary"], state["triage"]
    cats = "\n".join(
        f"- {c['category']}: first seen {c['first_seen']} (line {c['first_line']}), {c['count']} events, {c['error_count']} errors"
        for c in sorted(s["categories"], key=lambda c: (c["first_seen"] or "9999", c["first_line"]))
    )
    sigs = "\n".join(
        f"- x{x['count']} [{x['level']}] [{x['category']}] {x['first_seen']} -> {x['last_seen']}: {clip(x['signature'], 180)}"
        for x in s["signatures"][:8]
    )
    ev = "\n".join(f"L{n}: {text}" for n, text in evidence.items())
    changes = "\n".join(f"- L{c['line']} {c['timestamp']} [{c['service']}] {clip(c['message'], 200)}"
                        for c in s.get("change_events", [])) or "- none found"
    return f"""<role>You are the Root Cause Agent, a senior SRE doing incident root-cause analysis.</role>
<triage>{t['incident_title']} | severity {t['severity']} | {t['summary']}</triage>
<recent_changes_in_logs>
{changes}
</recent_changes_in_logs>
<categories_in_chronological_order>
{cats}
</categories_in_chronological_order>
<top_error_signatures>
{sigs}
</top_error_signatures>
<evidence_lines>
{ev}
</evidence_lines>
<category_guide>
Pick the category of the RESOURCE or COMPONENT that failed first, even if a code change caused it:
database = DB connections, connection pools (including connection leaks), slow queries, locks, replication
memory = heap / OOM / memory limits | disk = disk or volume space | tls_certificate = certificates, TLS handshakes
cache = Redis / Memcached | rate_limit = HTTP 429 / quotas | auth = 401 / 403 / tokens / credentials
kubernetes = probes / CrashLoop with no deeper cause | network = DNS / connectivity / unreachable dependencies
performance = latency or CPU with no deeper cause
application = code bugs (exceptions, null pointers, unhandled errors) - EVEN IF a new release introduced the bug;
              put the release in contributing_factors
deployment = a broken deploy/config itself (wrong config values, missing env vars, failed rollout) with no code exception
other = none fit
</category_guide>
<method>
1. Use chronology: the earliest abnormal signal is usually closest to the root cause.
2. Separate the root cause from symptoms (timeouts, 5xx, retries are usually symptoms).
3. Note contributing factors such as a recent deployment or traffic spike.
4. Cite evidence ONLY with line numbers that appear in <evidence_lines>.
5. Calibrate confidence: 0.9+ only when evidence is direct and unambiguous.
6. Be concise: root_cause max 2 sentences, reasoning max 80 words, max 5 evidence items, max 3 items per list.
</method>"""


def _heuristic(state: IncidentState, evidence: dict[int, str]) -> dict:
    summary = state["summary"]
    category = pick_primary_category(summary) or "other"
    pb = playbook_for(category)
    cited = []
    for sig in summary["signatures"]:
        if sig["category"] == category:
            cited.extend(sig["sample_lines"][:1])
    cited = [n for n in cited if n in evidence][:4]
    change_lines = {c["line"] for c in summary.get("change_events", [])}
    symptoms = [f"{c['category']} errors ({c['count']} events)" for c in summary["categories"]
                if c["category"] != category and c["is_symptom"]]
    first_problem = min((c["first_seen"] for c in summary["categories"] if c["first_seen"]), default=None)
    factors = [f"Change before the first error: {clip(c['message'], 160)} (line {c['line']})"
               for c in summary.get("change_events", [])
               if c["timestamp"] and first_problem and c["timestamp"] <= first_problem][:3]
    for c in summary.get("change_events", []):
        if len(cited) < 5 and c["line"] in evidence and c["timestamp"] and first_problem and c["timestamp"] <= first_problem:
            cited.append(c["line"])
    top = next((s for s in summary["signatures"] if s["category"] == category), None)
    return {
        "root_cause": pb["cause"] + (f" Primary signal: \"{clip(top['signature'], 140)}\"." if top else ""),
        "category": category,
        "confidence": 0.55 if cited else 0.35,
        "reasoning": (f"The earliest non-symptom error category is '{category}'. Later {', '.join(symptoms) or 'errors'} "
                      "are consistent with downstream effects of this failure."),
        "evidence": [{"line": n, "explanation": ("Change made shortly before the errors started" if n in change_lines
                                                 else "First occurrence of the primary error pattern")} for n in cited],
        "symptoms": symptoms,
        "contributing_factors": factors,
        "alternative_hypotheses": [],
    }


def root_cause_agent(state: IncidentState) -> dict:
    started = time.perf_counter()
    evidence_pool = _evidence_lines(state)
    result = call_json(agent=AGENT, tier="reasoning", prompt=_prompt(state, evidence_pool), schema=RootCause,
                       max_tokens=2000, overrides=state.get("overrides"))
    rc = result.data.model_dump() if result else _heuristic(state, evidence_pool)

    # Guardrail: drop hallucinated evidence and attach the real log text.
    all_lines = state["raw_log"].splitlines()
    verified, dropped = [], 0
    for ev in rc["evidence"]:
        n = ev["line"]
        if n in evidence_pool and 1 <= n <= len(all_lines):
            verified.append({**ev, "log": clip(all_lines[n - 1], 400)})
        else:
            dropped += 1
    rc["evidence"] = verified
    rc["evidence_dropped"] = dropped
    if not verified:
        rc["confidence"] = round(max(0.1, rc["confidence"] - 0.3), 2)
    rc["needs_human_review"] = rc["confidence"] < 0.5
    rc["category_label"] = playbook_for(rc["category"])["label"]

    detail = f"{rc['category_label']} (confidence {rc['confidence']:.0%}), {len(verified)} evidence lines verified"
    if dropped:
        detail += f", {dropped} unverifiable citation(s) removed"
    return {"root_cause": rc, "trace": [trace_entry(AGENT, started, detail, result)]}
