"""Budget guard and visitor-supplied keys (no network: a fake chat model records the key it receives)."""
import json

from config import SAMPLE_LOGS_DIR
from llm import client
from orchestration.graph import build_graph, run_until_approval, total_cost
from tests.test_llm_path import FakeChat

TEXT = (SAMPLE_LOGS_DIR / "db_pool_exhaustion.log").read_text(encoding="utf-8")


def _fake(monkeypatch, seen: list):
    def make(model, max_tokens, api_key=None):
        seen.append(api_key)
        return FakeChat()
    monkeypatch.setattr(client, "_chat_model", make)


def _modes(state):
    return {t["agent"]: t["mode"] for t in state["trace"] if t["agent"] in ("Root Cause Agent", "Remediation Agent")}


def test_cache_only_uses_cache_but_makes_no_new_calls(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "host-key")
    seen: list = []
    _fake(monkeypatch, seen)
    run_until_approval(build_graph(), TEXT, "db.log")               # fills the cache
    seen.clear()

    _, cached = run_until_approval(build_graph(), TEXT, "db.log", {"cache_only": True})
    assert seen == [] and set(_modes(cached).values()) == {"llm (cached)"}  # cache still allowed

    _, fresh = run_until_approval(build_graph(), TEXT.replace("checkout", "basket"), "new.log", {"cache_only": True})
    assert seen == []                                                 # no new AI calls once limited
    rca = next(t for t in fresh["trace"] if t["agent"] == "Root Cause Agent")
    assert rca["mode"] == "heuristic" and "hourly AI limit" in rca["detail"]
    assert total_cost(fresh) == 0


def test_daily_budget_stops_new_calls(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "host-key")
    monkeypatch.setenv("OPSPILOT_DAILY_BUDGET_USD", "0.000001")
    seen: list = []
    _fake(monkeypatch, seen)
    _, first = run_until_approval(build_graph(), TEXT, "db.log")
    assert total_cost(first) > 0 and client.host_spend_today() > 0
    seen.clear()
    _, second = run_until_approval(build_graph(), TEXT.replace("checkout", "basket"), "new.log")
    assert seen == [] and "AI budget is used up" in " ".join(t["detail"] for t in second["trace"])


def test_visitor_key_is_used_and_never_stored(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")                       # no host key at all
    monkeypatch.setenv("OPSPILOT_DAILY_BUDGET_USD", "0.000001")        # host budget must not apply to visitors
    seen: list = []
    _fake(monkeypatch, seen)
    secret = "sk-or-visitor-secret-123"
    ref = client.register_user_key(secret)
    _, state = run_until_approval(build_graph(), TEXT, "db.log", {"key_ref": ref, "cache_only": True})
    assert seen and set(seen) == {secret}                             # their key reached the model
    assert set(_modes(state).values()) == {"llm"}                      # limits don't apply to their key
    assert client.host_spend_today() == 0                              # not counted against the host
    assert secret not in json.dumps(state, default=str)                # only the opaque ref is in state
    client.forget_user_key(ref)
    assert ref not in client._USER_KEYS


def test_numeric_settings_are_forgiving(monkeypatch):
    from config import get_settings
    monkeypatch.setenv("OPSPILOT_AI_LIMIT_PER_HOUR", "five")
    monkeypatch.setenv("OPSPILOT_DAILY_BUDGET_USD", "-3")
    s = get_settings()
    assert s.ai_limit_per_hour == 0 and s.daily_budget_usd == 0       # invalid or negative -> no limit
