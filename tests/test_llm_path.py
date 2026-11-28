"""Exercises the LLM code path with a fake chat model (no network):
JSON validation, repair retry, caching, token/cost accounting, evidence guardrail."""
import json

from langchain_core.messages import AIMessage

from config import SAMPLE_LOGS_DIR
from llm import client
from orchestration.graph import build_graph, run_until_approval, total_cost

RESPONSES = {
    "Log Intelligence Agent": {
        "incident_title": "Checkout failing: DB pool exhausted", "summary": "Checkout requests fail.",
        "severity": "P1", "affected_services": ["checkout-service"], "key_signals": ["pool exhausted"],
        "business_impact": "Orders cannot be placed.",
    },
    "Root Cause Agent": {
        "root_cause": "Connection leak in checkout-service v2.14.0 exhausted the DB pool.", "category": "database",
        "confidence": 0.9, "reasoning": "Pool usage climbed after deploy.",
        "evidence": [{"line": 999999, "explanation": "hallucinated line"}],  # must be removed by the guardrail
        "symptoms": ["503s"], "contributing_factors": ["deploy v2.14.0"],
        "alternative_hypotheses": [{"hypothesis": "DB down", "why_less_likely": "no DB errors"}],
    },
    "Remediation Agent": {
        "recommendations": [{"title": "Restart", "action": "Rolling restart", "rationale": "frees connections",
                             "commands": ["kubectl rollout restart deployment/checkout-service"], "risk": "medium",
                             "priority": "immediate", "source": "database-connection-pool.md"}],
        "rollback_plan": "Roll back to v2.13", "verification_steps": ["Error rate back to baseline"],
    },
    "Cookbook Agent": {
        "title": "Runbook", "phases": [{"name": n, "steps": ["do it"]} for n in ("Triage", "Mitigate", "Fix", "Verify", "Prevent")],
        "communication_note": "Investigating.",
    },
}


class FakeChat:
    calls = 0

    def invoke(self, messages, config=None):
        FakeChat.calls += 1
        agent = config["run_name"]
        # first call for the root-cause agent returns broken JSON to exercise the repair retry
        if agent == "Root Cause Agent" and not any(isinstance(m, AIMessage) for m in messages):
            return AIMessage(content="not json", usage_metadata={"input_tokens": 100, "output_tokens": 5, "total_tokens": 105})
        return AIMessage(content="```json\n" + json.dumps(RESPONSES[agent]) + "\n```",
                         usage_metadata={"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200})


def test_llm_path(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(client, "_chat_model", lambda model, max_tokens: FakeChat())
    text = (SAMPLE_LOGS_DIR / "db_pool_exhaustion.log").read_text(encoding="utf-8")

    FakeChat.calls = 0
    _, state = run_until_approval(build_graph(), text, "db.log")
    assert FakeChat.calls == 5  # 4 agents + 1 repair retry
    assert state["triage"]["incident_title"].startswith("Checkout failing")
    rc = state["root_cause"]
    assert rc["evidence"] == [] and rc["evidence_dropped"] == 1
    assert rc["confidence"] == 0.6  # 0.9 - 0.3 penalty for no verified evidence
    assert state["remediation"]["recommendations"][0]["source"] == "database-connection-pool.md"
    assert total_cost(state) > 0
    modes = {t["agent"]: t["mode"] for t in state["trace"]}
    assert modes["Root Cause Agent"] == "llm"

    # second identical run is served entirely from cache
    FakeChat.calls = 0
    _, state2 = run_until_approval(build_graph(), text, "db.log")
    assert FakeChat.calls == 0
    assert total_cost(state2) == 0
    assert {t["mode"] for t in state2["trace"] if t["agent"] == "Root Cause Agent"} == {"llm (cached)"}


def test_llm_failure_falls_back(monkeypatch):
    class Broken:
        def invoke(self, *a, **k):
            raise ConnectionError("provider down")

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(client, "_chat_model", lambda model, max_tokens: Broken())
    text = (SAMPLE_LOGS_DIR / "tls_cert_expiry.log").read_text(encoding="utf-8")
    _, state = run_until_approval(build_graph(), text, "tls.log")
    assert state["root_cause"]["category"] == "tls_certificate"
    rca = next(t for t in state["trace"] if t["agent"] == "Root Cause Agent")
    assert rca["mode"] == "heuristic" and "provider down" in rca["detail"]
