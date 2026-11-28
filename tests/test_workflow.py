"""End-to-end graph tests in offline (heuristic) mode."""
from config import SAMPLE_LOGS_DIR
from orchestration.graph import build_graph, is_waiting_for_approval, resume, run_until_approval

EXPECTED = {
    "db_pool_exhaustion.log": "database",
    "k8s_oom_crashloop.log": "memory",
    "tls_cert_expiry.log": "tls_certificate",
    "disk_full.log": "disk",
    "api_rate_limit.log": "rate_limit",
    "auth_failure_with_injection.log": "auth",
    "bad_deploy_null_pointer.log": "application",
    "redis_cache_outage.log": "cache",
    "slow_query_missing_index.log": "database",
}


def test_change_events_become_contributing_factors():
    _, _, state = _run("bad_deploy_null_pointer.log")
    assert state["summary"]["change_events"]
    assert any("v3.8.0" in f for f in state["root_cause"]["contributing_factors"])


def _run(name: str):
    graph = build_graph()
    config, state = run_until_approval(graph, (SAMPLE_LOGS_DIR / name).read_text(encoding="utf-8"), name)
    return graph, config, state


def test_all_scenarios_find_expected_root_cause():
    for name, category in EXPECTED.items():
        _, _, state = _run(name)
        assert state["root_cause"]["category"] == category, name
        assert state["root_cause"]["evidence"], name


def test_full_flow_pauses_for_approval_then_finishes():
    graph, config, state = _run("db_pool_exhaustion.log")
    assert is_waiting_for_approval(graph, config)
    assert state["jira_draft"]["summary"].startswith("[")
    assert state["slack_draft"]["blocks"]
    assert state["redaction"]["total"] >= 3          # password, IP, email, api key in the sample
    assert "S3cr3tPassw0rd" not in state["raw_log"]

    agents = {t["agent"] for t in state["trace"]}
    for agent in ("Security Guard", "Log Intelligence Agent", "Root Cause Agent", "Knowledge Agent",
                  "Remediation Agent", "Cookbook Agent", "Jira Agent", "Notification Agent"):
        assert agent in agents

    final = resume(graph, config, {"jira": True, "slack": True})
    assert final["status"] == "completed"
    assert final["jira_result"]["status"] == "skipped"   # not configured in tests
    assert final["slack_result"]["status"] == "skipped"
    assert not is_waiting_for_approval(graph, config)


def test_declining_skips_dispatch():
    graph, config, _ = _run("tls_cert_expiry.log")
    final = resume(graph, config, {"jira": False, "slack": False})
    assert final["status"] == "completed"
    assert "jira_result" not in final


def test_healthy_log_short_circuits():
    graph, config, state = _run("healthy_service.log")
    assert state["status"] == "healthy"
    assert "root_cause" not in state
    assert not is_waiting_for_approval(graph, config)
