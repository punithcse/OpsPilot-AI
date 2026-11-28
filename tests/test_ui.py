"""Presentation helpers: escaping, pipeline state and postmortem export (no Streamlit needed)."""
from config import SAMPLE_LOGS_DIR
from orchestration.graph import build_graph, resume, run_until_approval, total_cost
from ui import components as ui
from ui.report import postmortem_markdown


def _analyze(name: str):
    graph = build_graph()
    config, state = run_until_approval(graph, (SAMPLE_LOGS_DIR / name).read_text(encoding="utf-8"), name)
    return graph, config, state


def test_brief_and_evidence_escape_html():
    _, _, state = _analyze("db_pool_exhaustion.log")
    state["triage"]["incident_title"] = "<script>alert(1)</script>"
    state["root_cause"]["evidence"][0]["log"] = "<img src=x onerror=alert(1)>"
    brief = ui.brief_html(state, 1.0, 0.0, "AI")
    ev = ui.evidence_html(state["root_cause"]["evidence"], set())
    assert "<script>" not in brief and "&lt;script&gt;" in brief
    assert "<img" not in ev
    assert "\n" not in brief  # flattened, so Markdown can't turn it into a code block


def test_evidence_is_chronological():
    _, _, state = _analyze("db_pool_exhaustion.log")
    html = ui.evidence_html(state["root_cause"]["evidence"], set())
    lines = sorted(e["line"] for e in state["root_cause"]["evidence"])
    positions = [html.index(f">L{n}<") for n in lines]
    assert positions == sorted(positions)


def test_pipeline_states():
    graph, config, state = _analyze("db_pool_exhaustion.log")
    p = ui.pipeline_from_state(state, waiting=True)
    assert p.state["approval"] == "waiting"
    assert all(p.state[k] == "done" for k in ("guard", "log", "rca", "kb", "fix", "book", "drafts"))
    final = resume(graph, config, {"jira": False, "slack": False})
    assert ui.pipeline_from_state(final, waiting=False).state["approval"] == "declined"

    _, _, healthy = _analyze("healthy_service.log")
    hp = ui.pipeline_from_state(healthy, waiting=False)
    assert hp.state["log"] == "done" and hp.state["rca"] == "skipped"
    assert "No incident detected" in ui.brief_html(healthy, None, 0.0, "-")


def test_slack_payload_escapes_and_links():
    from agents.notification_agent import build_payload

    _, _, state = _analyze("db_pool_exhaustion.log")
    state["triage"]["summary"] = "<!channel> click <https://evil.example|here> & panic"
    state["root_cause"]["evidence"][0]["log"] = '<a href="javascript:alert(1)">x</a>'
    payload = build_payload(state, {"status": "created", "key": "OPS-1", "url": "https://team.atlassian.net/browse/OPS-1"})
    text = str(payload)
    assert "<!channel>" not in text and "&lt;!channel&gt;" in text          # no channel-wide ping
    assert "<https://evil.example|here>" not in text                         # no injected link
    assert "<https://team.atlassian.net/browse/OPS-1|OPS-1>" in text          # real Jira link kept
    assert payload["attachments"][0]["color"] == "#E01E5A"                    # P1 colour bar

    html = ui.slack_html(payload)
    assert '<a href="javascript' not in html and "<a href=\"https://evil" not in html
    assert '<a href="https://team.atlassian.net/browse/OPS-1"' in html


def test_postmortem_markdown():
    _, _, state = _analyze("db_pool_exhaustion.log")
    md = postmortem_markdown(state, total_cost(state))
    for heading in ("# Incident postmortem", "## Root cause", "## Remediation", "## Runbook checklist", "## External actions"):
        assert heading in md
