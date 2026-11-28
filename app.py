"""OpsPilot AI - Streamlit dashboard.  Run:  streamlit run app.py"""
from __future__ import annotations

import json
import os

import streamlit as st

st.set_page_config(page_title="OpsPilot AI - Incident Intelligence", page_icon="🛰️", layout="wide")

# Streamlit Cloud secrets -> environment (before anything reads settings)
try:
    for _k, _v in st.secrets.items():
        if isinstance(_v, (str, int, float, bool)):
            os.environ.setdefault(_k, str(_v))
except Exception:
    pass

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402

from config import (  # noqa: E402
    EVALS_DIR, FAST_MODEL_CHOICES, REASONING_MODEL_CHOICES, SAMPLE_LOGS_DIR, get_settings,
)
from orchestration.graph import (  # noqa: E402
    AGENT_NODES, build_graph, is_waiting_for_approval, prepare_input, resume, total_cost, total_tokens,
)
from rag import retriever  # noqa: E402
from storage import history  # noqa: E402

MAX_BYTES = 20 * 1024 * 1024
SEVERITY_COLOR = {"P1": "#FF4B4B", "P2": "#FF8C42", "P3": "#F5C518", "P4": "#9AA4B2"}
LEVEL_COLORS = {"CRITICAL": "#B3001B", "ERROR": "#FF4B4B", "WARN": "#FFA62B", "INFO": "#5C6B80"}
SAMPLES = {
    "db_pool_exhaustion.log": "🛒 Checkout outage - DB connection pool exhaustion",
    "k8s_oom_crashloop.log": "☸️ Recommendations down - OOMKilled / CrashLoop (JSON logs)",
    "tls_cert_expiry.log": "🔐 Payments failing - expired partner TLS certificate",
    "disk_full.log": "💾 Orders failing - disk full on database volume (key=value logs)",
    "api_rate_limit.log": "📧 Emails failing - third-party API rate limiting",
    "auth_failure_with_injection.log": "🛡️ Auth failures + prompt-injection attempt",
    "bad_deploy_null_pointer.log": "🚢 Cart errors after release v3.8.0 - NullPointerException",
    "redis_cache_outage.log": "🧠 Logins & carts failing - Redis cache outage",
    "slow_query_missing_index.log": "🐢 Order history timing out - slow query after migration",
    "healthy_service.log": "✅ Healthy service (no incident)",
}

st.markdown("""
<style>
.block-container {padding-top: 1.6rem;}
div[data-testid="stMetric"] {background: rgba(79,139,249,0.07); border: 1px solid rgba(79,139,249,0.25);
    border-radius: 10px; padding: 10px 14px;}
.op-hero h1 {margin-bottom: 0; font-size: 2.1rem;}
.op-hero p {color: #9AA4B2; margin-top: 2px;}
.op-badge {display:inline-block; padding:2px 10px; border-radius:999px; font-size:0.78rem; font-weight:600;
    margin-right:6px; border:1px solid rgba(255,255,255,0.15);}
.op-card {border:1px solid rgba(255,255,255,0.10); border-radius:12px; padding:14px 18px; margin-bottom:10px;
    background: rgba(255,255,255,0.02);}
</style>
""", unsafe_allow_html=True)


def badge(text: str, color: str = "#4F8BF9") -> str:
    return f'<span class="op-badge" style="background:{color}22;color:{color};border-color:{color}66">{text}</span>'


@st.cache_resource(show_spinner=False)
def get_graph():
    return build_graph()


@st.cache_resource(show_spinner="Loading runbook knowledge base (first run downloads a small embedding model)...")
def warm_knowledge_base() -> str:
    return retriever.warm_up()


# ------------------------------------------------------------------ sidebar
def sidebar() -> dict:
    s = get_settings()
    with st.sidebar:
        st.markdown("## 🛰️ OpsPilot AI")
        st.caption("Multi-agent incident intelligence")
        st.markdown("#### System status")
        st.markdown(f"{'🟢' if s.llm_enabled else '🟡'} **LLM** - {'OpenRouter connected' if s.llm_enabled else 'heuristic mode (no API key)'}")
        st.markdown(f"🟢 **RAG** - {warm_knowledge_base()}")
        st.markdown(f"{'🟢' if s.langsmith_enabled else '⚪'} **LangSmith** - {'tracing on' if s.langsmith_enabled else 'off'}")
        st.markdown(f"{'🟢' if s.jira_enabled else '⚪'} **Jira** - {'connected' if s.jira_enabled else 'preview only'}")
        st.markdown(f"{'🟢' if s.slack_enabled else '⚪'} **Slack** - {'connected' if s.slack_enabled else 'preview only'}")

        st.markdown("#### Models (cost-aware routing)")
        fast_opts = list(dict.fromkeys([s.fast_model, *FAST_MODEL_CHOICES]))
        reason_opts = list(dict.fromkeys([s.reasoning_model, *REASONING_MODEL_CHOICES]))
        fast = st.selectbox("Fast model - triage & checklist", fast_opts, disabled=not s.llm_enabled)
        reasoning = st.selectbox("Reasoning model - root cause & fixes", reason_opts, disabled=not s.llm_enabled)
        st.caption("Parsing, grouping, redaction and retrieval run without an LLM. "
                   "Identical prompts are served from cache at $0.")
    return {"fast_model": fast, "reasoning_model": reasoning}


# ------------------------------------------------------------------ run graph
def run_analysis(text: str, filename: str, overrides: dict) -> None:
    graph = get_graph()
    initial = prepare_input(text, filename, overrides)
    config = {"configurable": {"thread_id": initial["incident_id"]}, "run_name": f"OpsPilot {initial['incident_id']}"}
    with st.status("🤖 Agents are investigating the incident...", expanded=True) as status:
        for entry in initial["trace"]:
            status.write(f"🛡️ **{entry['agent']}** - {entry['detail']}")
        for update in graph.stream(initial, config, stream_mode="updates"):
            for node, payload in update.items():
                if node == "__interrupt__":
                    status.write("⏸️ **Human Approval Gate** - waiting for your decision on Jira & Slack")
                    continue
                entries = payload.get("trace", []) if isinstance(payload, dict) else []
                for entry in entries:
                    status.write(f"✅ **{entry['agent']}** - {entry['detail']}  `{entry['mode']}` · {entry['duration_s']}s")
                if not entries:
                    status.write(f"✅ **{AGENT_NODES.get(node, node)}**")
        status.update(label="Investigation complete", state="complete", expanded=False)
    st.session_state["config"] = config
    st.session_state["result"] = graph.get_state(config).values


# ------------------------------------------------------------------ result views
def kpis(state: dict) -> None:
    s, t = state["summary"], state["triage"]
    rc = state.get("root_cause") or {}
    lc = s["level_counts"]
    cols = st.columns(6)
    cols[0].metric("Log events", f"{s['total_lines']:,}")
    cols[1].metric("Errors", f"{lc['CRITICAL'] + lc['ERROR']:,}")
    cols[2].metric("Warnings", f"{lc['WARN']:,}")
    cols[3].metric("Severity", t["severity"])
    cols[4].metric("RCA confidence", f"{rc['confidence']:.0%}" if rc else "-")
    cols[5].metric("AI cost", f"${total_cost(state):.4f}", f"{total_tokens(state):,} tokens", delta_color="off")


def view_overview(state: dict) -> None:
    s, t = state["summary"], state["triage"]
    st.markdown(f"### {t['incident_title']}")
    st.markdown(badge(t["severity"], SEVERITY_COLOR.get(t["severity"], "#4F8BF9"))
                + "".join(badge(x, "#4F8BF9") for x in (t.get("affected_services") or [])[:6]), unsafe_allow_html=True)
    st.write(t["summary"])
    if t.get("business_impact"):
        st.info(f"**Business impact:** {t['business_impact']}")
    if t.get("key_signals"):
        st.markdown("**Key signals**")
        for sig in t["key_signals"]:
            st.markdown(f"- {sig}")

    if s["timeline"]:
        df = pd.DataFrame(s["timeline"]).melt(id_vars="minute", var_name="level", value_name="events")
        df = df[df["events"] > 0]
        chart = alt.Chart(df).mark_bar().encode(
            x=alt.X("minute:N", title="Minute", axis=alt.Axis(labelAngle=-45, labelOverlap=True)),
            y=alt.Y("events:Q", title="Events"),
            color=alt.Color("level:N", scale=alt.Scale(domain=list(LEVEL_COLORS), range=list(LEVEL_COLORS.values()))),
            tooltip=["minute", "level", "events"],
        ).properties(height=260, title="Incident timeline (events per minute)")
        st.altair_chart(chart, use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Problem events by category**")
        if s["categories"]:
            cat_df = pd.DataFrame(s["categories"])[["category", "count", "error_count", "first_seen", "is_symptom"]]
            st.dataframe(cat_df, hide_index=True, use_container_width=True)
    with c2:
        st.markdown("**Problem events by service**")
        if s["services"]:
            st.bar_chart(pd.Series(s["services"], name="events"), horizontal=True, height=220)
    st.markdown("**Top error signatures** (similar messages grouped)")
    if s["signatures"]:
        st.dataframe(pd.DataFrame(s["signatures"])[["level", "category", "count", "first_seen", "services", "signature"]],
                     hide_index=True, use_container_width=True)


def view_root_cause(rc: dict) -> None:
    st.markdown(f'<div class="op-card"><h4 style="margin-top:0">🎯 {rc["category_label"]}</h4>{rc["root_cause"]}</div>',
                unsafe_allow_html=True)
    st.progress(min(max(rc["confidence"], 0.0), 1.0), text=f"Confidence {rc['confidence']:.0%}")
    if rc.get("needs_human_review"):
        st.warning("Low confidence - a human should confirm this root cause before acting.")
    if rc.get("evidence_dropped"):
        st.caption(f"🛡️ Guardrail removed {rc['evidence_dropped']} citation(s) that did not match real log lines.")
    st.markdown("**Reasoning**")
    st.write(rc["reasoning"])
    st.markdown("**Evidence from the logs**")
    if rc["evidence"]:
        st.dataframe(pd.DataFrame(rc["evidence"])[["line", "log", "explanation"]], hide_index=True, use_container_width=True)
    else:
        st.caption("No verified evidence lines.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Symptoms (not the root cause)**")
        for x in rc.get("symptoms") or ["-"]:
            st.markdown(f"- {x}")
    with c2:
        st.markdown("**Contributing factors**")
        for x in rc.get("contributing_factors") or ["-"]:
            st.markdown(f"- {x}")
    if rc.get("alternative_hypotheses"):
        st.markdown("**Alternative hypotheses considered**")
        for alt_h in rc["alternative_hypotheses"]:
            st.markdown(f"- **{alt_h['hypothesis']}** - {alt_h['why_less_likely']}")


def view_knowledge(k: dict) -> None:
    st.caption(f"Retrieval backend: **{k['backend']}** · query: _{k['query'][:200]}_")
    for d in k["documents"]:
        with st.expander(f"📘 {d['title']} - `{d['source']}` · relevance {d['score']}"):
            st.markdown(d["text"])
    st.markdown("**Similar past incidents (incident memory)**")
    if k.get("similar_incidents"):
        st.dataframe(pd.DataFrame(k["similar_incidents"]), hide_index=True, use_container_width=True)
    else:
        st.caption("No earlier incidents with this root-cause category yet.")


def view_remediation(plan: dict) -> None:
    prio_color = {"immediate": "#FF4B4B", "short-term": "#FFA62B", "long-term": "#4F8BF9"}
    risk_color = {"low": "#2ECC71", "medium": "#FFA62B", "high": "#FF4B4B"}
    for i, r in enumerate(plan["recommendations"], 1):
        with st.container(border=True):
            st.markdown(f"**{i}. {r['title']}**  " + badge(r["priority"], prio_color.get(r["priority"], "#4F8BF9"))
                        + badge(f"risk: {r['risk']}", risk_color.get(r["risk"], "#9AA4B2")), unsafe_allow_html=True)
            st.write(r["action"])
            st.caption(f"Why: {r['rationale']}  ·  Source: {r['source']}")
            if r.get("commands"):
                st.code("\n".join(r["commands"]), language="bash")
    st.caption("⚠️ Commands are suggestions for a human operator. OpsPilot never executes infrastructure changes.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Rollback plan**")
        st.write(plan.get("rollback_plan", "-"))
    with c2:
        st.markdown("**How to verify recovery**")
        for v in plan.get("verification_steps", []):
            st.markdown(f"- {v}")


def view_cookbook(cb: dict, incident_id: str, prefix: str) -> None:
    st.markdown(f"### {cb['title']}")
    cols = st.columns(len(cb["phases"]) or 1)
    for col, (pi, phase) in zip(cols, enumerate(cb["phases"])):
        with col:
            st.markdown(f"**{phase['name']}**")
            for si, step in enumerate(phase["steps"]):
                st.checkbox(step, key=f"{prefix}-chk-{incident_id}-{pi}-{si}")
    st.info(f"📣 Stakeholder update: {cb['communication_note']}")
    st.download_button("⬇️ Download runbook (Markdown)", cb["markdown"], file_name=f"{incident_id}-runbook.md",
                       mime="text/markdown", key=f"{prefix}-dl-{incident_id}")


def slack_preview(payload: dict) -> None:
    for block in payload.get("blocks", []):
        if block["type"] == "header":
            st.markdown(f"**{block['text']['text']}**")
        elif block["type"] == "section" and "text" in block:
            st.markdown(block["text"]["text"].replace("\n- ", "\n• "))
        elif block["type"] == "section" and "fields" in block:
            cols = st.columns(len(block["fields"]))
            for c, f in zip(cols, block["fields"]):
                c.markdown(f["text"].replace("*", "**", 2))
        elif block["type"] == "context":
            st.caption(block["elements"][0]["text"])


def view_actions(state: dict, waiting: bool, readonly: bool, prefix: str) -> None:
    s = get_settings()
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### 🎫 Jira ticket")
        d = state["jira_draft"]
        with st.container(border=True):
            st.markdown(f"**{d['summary']}**")
            st.markdown(badge(f"priority: {d['priority']}", "#FF8C42") + "".join(badge(l, "#9AA4B2") for l in d["labels"]),
                        unsafe_allow_html=True)
            for heading, body in d["sections"][:4]:
                st.markdown(f"**{heading}**")
                if isinstance(body, list):
                    for b in body[:5]:
                        st.markdown(f"- {b}")
                else:
                    st.write(body)
    with c2:
        st.markdown("#### 💬 Slack alert")
        with st.container(border=True):
            slack_preview(state["slack_draft"])

    if waiting and not readonly:
        st.markdown("#### ✋ Human approval required")
        st.caption("Nothing is sent outside OpsPilot until you approve it.")
        a1, a2 = st.columns(2)
        want_jira = a1.checkbox("Create Jira ticket", value=True, key=f"{prefix}-want-jira",
                                help=None if s.jira_enabled else "Jira not configured - the action will be skipped")
        want_slack = a2.checkbox("Send Slack alert", value=True, key=f"{prefix}-want-slack",
                                 help=None if s.slack_enabled else "Slack not configured - the action will be skipped")
        if not (s.jira_enabled and s.slack_enabled):
            st.caption("Integrations that are not configured are shown as previews and will be reported as skipped.")
        b1, b2, _ = st.columns([1, 1, 3])
        if b1.button("✅ Approve & execute", type="primary", use_container_width=True, key=f"{prefix}-approve"):
            with st.spinner("Executing approved actions..."):
                st.session_state["result"] = resume(get_graph(), st.session_state["config"],
                                                    {"jira": want_jira, "slack": want_slack})
            st.rerun()
        if b2.button("Decline", use_container_width=True, key=f"{prefix}-decline"):
            st.session_state["result"] = resume(get_graph(), st.session_state["config"], {"jira": False, "slack": False})
            st.rerun()
        return

    st.markdown("#### Action results")
    approval = state.get("approval") or {}
    if not approval:
        st.caption("No approval decision recorded.")
        return
    jr, sr = state.get("jira_result"), state.get("slack_result")
    if jr:
        if jr.get("status") == "created":
            st.success(f"Jira ticket created: [{jr['key']}]({jr['url']})")
        elif jr.get("status") == "skipped":
            st.info(f"Jira: {jr['reason']}")
        else:
            st.error(f"Jira: {jr.get('reason')}")
    if sr:
        if sr.get("status") == "sent":
            st.success("Slack alert sent.")
        elif sr.get("status") == "skipped":
            st.info(f"Slack: {sr['reason']}")
        else:
            st.error(f"Slack: {sr.get('reason')}")
    if not (approval.get("jira") or approval.get("slack")):
        st.info("External actions were declined.")


def view_trace(state: dict) -> None:
    s = get_settings()
    trace = state.get("trace", [])
    if trace:
        df = pd.DataFrame(trace)[["at", "agent", "status", "mode", "model", "input_tokens", "output_tokens",
                                  "cost_usd", "duration_s", "detail"]]
        st.dataframe(df, hide_index=True, use_container_width=True)
    c1, c2, c3 = st.columns(3)
    c1.metric("Total tokens", f"{total_tokens(state):,}")
    c2.metric("Total cost", f"${total_cost(state):.4f}")
    c3.metric("LLM calls served from cache", sum(1 for t in trace if t.get("mode") == "llm (cached)"))
    if s.langsmith_enabled:
        st.markdown(f"🔎 Full traces in LangSmith project **{s.langsmith_project}**: https://smith.langchain.com")


def view_security(state: dict) -> None:
    red = state.get("redaction") or {"total": 0, "by_type": {}}
    st.metric("Sensitive values redacted before AI processing", red["total"])
    if red["by_type"]:
        st.dataframe(pd.DataFrame([{"type": k, "count": v} for k, v in red["by_type"].items()]),
                     hide_index=True, use_container_width=True)
    st.markdown("""
- **Redaction first:** secrets, tokens, passwords, emails, IPs and card numbers are masked *before* the log enters the agent graph - nothing sensitive reaches the LLM, Jira or Slack.
- **Prompt-injection defence:** every agent treats log text as untrusted data and never follows instructions inside it.
- **Hallucination guardrail:** root-cause evidence is checked against real log line numbers; unverifiable citations are removed and confidence is reduced.
- **Human in the loop:** Jira tickets and Slack alerts require explicit approval (LangGraph interrupt).
- **No auto-remediation:** commands are suggestions only; OpsPilot never touches infrastructure.
""")


def render_results(state: dict, waiting: bool, readonly: bool = False, prefix: str = "live") -> None:
    kpis(state)
    if not state["triage"].get("is_incident"):
        st.success(f"✅ {state['triage']['summary']}")
        view_overview(state)
        return
    tabs = st.tabs(["📊 Overview", "🎯 Root cause", "📚 Knowledge (RAG)", "🛠️ Remediation", "✅ Runbook checklist",
                    "🎫 Jira & Slack" + (" ⏸️" if waiting and not readonly else ""), "🧠 Agent trace", "🛡️ Security"])
    with tabs[0]:
        view_overview(state)
    with tabs[1]:
        view_root_cause(state["root_cause"])
    with tabs[2]:
        view_knowledge(state["knowledge"])
    with tabs[3]:
        view_remediation(state["remediation"])
    with tabs[4]:
        view_cookbook(state["cookbook"], state.get("incident_id", "incident"), prefix)
    with tabs[5]:
        view_actions(state, waiting, readonly, prefix)
    with tabs[6]:
        view_trace(state)
    with tabs[7]:
        view_security(state)


# ------------------------------------------------------------------ pages
def page_analyze(overrides: dict) -> None:
    left, right = st.columns([3, 2])
    with left:
        uploaded = st.file_uploader("Upload application / infrastructure logs", type=["log", "txt", "json", "jsonl"],
                                    help="Plain text, key=value or JSON-lines logs, up to 20 MB")
    with right:
        sample = st.selectbox("...or try a sample incident", ["-"] + list(SAMPLES), format_func=lambda x: SAMPLES.get(x, "-"))

    text, name = None, None
    if uploaded is not None:
        data = uploaded.getvalue()
        if len(data) > MAX_BYTES:
            st.error("File is larger than 20 MB. Upload a smaller excerpt around the incident window.")
            return
        text, name = data.decode("utf-8", errors="replace"), uploaded.name
    elif sample != "-":
        path = SAMPLE_LOGS_DIR / sample
        text, name = path.read_text(encoding="utf-8"), sample

    if text is not None:
        with st.expander(f"Preview: {name} ({len(text.splitlines()):,} lines)"):
            st.code("\n".join(text.splitlines()[:40]), language="log")
        if st.button("🚀 Analyze incident", type="primary"):
            if not text.strip():
                st.error("The file is empty.")
                return
            run_analysis(text, name, overrides)

    result = st.session_state.get("result")
    if result and result.get("summary"):
        st.divider()
        waiting = is_waiting_for_approval(get_graph(), st.session_state["config"])
        status = "awaiting approval" if waiting else result.get("status")
        st.caption(f"Incident **{result['incident_id']}** · file `{result.get('filename')}` · status **{status}**")
        render_results(result, waiting)


def page_history() -> None:
    rows = history.list_incidents()
    if not rows:
        st.info("No incidents analysed yet.")
        return
    df = pd.DataFrame(rows)
    st.dataframe(df[["id", "created_at", "filename", "severity", "category", "title", "confidence", "jira_key",
                     "slack_sent", "cost_usd"]], hide_index=True, use_container_width=True)
    chosen = st.selectbox("Open an incident report", [r["id"] for r in rows], key="hist-select")
    report = history.get_incident_report(chosen) if chosen else None
    if report and report.get("summary") and report.get("triage"):
        render_results(report, waiting=False, readonly=True, prefix="hist")


def page_evals() -> None:
    st.markdown("Evaluates root-cause accuracy against labelled incident scenarios (`evals/dataset.json`).")
    results_path = EVALS_DIR / "results.json"
    if st.button("▶️ Run evaluation suite", key="run-evals"):
        from evals.run_evals import run_evals
        with st.spinner("Running all scenarios through the agent graph..."):
            run_evals()
    if results_path.exists():
        res = json.loads(results_path.read_text(encoding="utf-8"))
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Root-cause accuracy", f"{res['category_accuracy']:.0%}")
        c2.metric("Severity accuracy", f"{res['severity_accuracy']:.0%}")
        c3.metric("Evidence verified", f"{res['evidence_rate']:.0%}")
        c4.metric("Eval cost", f"${res['total_cost_usd']:.4f}")
        st.caption(f"Run at {res['run_at']} · mode: {res['mode']}")
        st.dataframe(pd.DataFrame(res["cases"]), hide_index=True, use_container_width=True)
    else:
        st.info("No eval results yet - run the suite.")


def page_architecture() -> None:
    st.markdown("#### Agent workflow (LangGraph)")
    st.graphviz_chart("""
digraph G {
  rankdir=LR; bgcolor="transparent";
  node [shape=box, style="rounded,filled", fillcolor="#1F2A44", color="#4F8BF9", fontcolor="white", fontname="Helvetica"];
  edge [color="#9AA4B2", fontcolor="#9AA4B2"];
  upload [label="Log upload", fillcolor="#2B2B2B"];
  guard [label="Security Guard\\n(redaction)", fillcolor="#3A1F2B", color="#FF4B4B"];
  log [label="1. Log Intelligence\\nparse · classify · triage"];
  rca [label="2. Root Cause\\nreasoning model + guardrail"];
  kb [label="3. Knowledge\\nLlamaIndex + LanceDB"];
  rem [label="4. Remediation"];
  cook [label="5. Cookbook"];
  jira [label="6. Jira Agent"];
  slack [label="7. Notification Agent"];
  gate [label="Human approval\\n(interrupt)", fillcolor="#3D3415", color="#F5C518"];
  disp [label="Dispatch\\nJira API · Slack webhook"];
  fin [label="Finalize\\nhistory · cost"];
  upload -> guard -> log;
  log -> rca [label="incident"]; log -> fin [label="healthy", style=dashed];
  rca -> kb -> rem -> cook;
  cook -> jira; cook -> slack;
  jira -> gate; slack -> gate;
  gate -> disp [label="approved"]; gate -> fin [label="declined", style=dashed];
  disp -> fin;
}
""")
    st.markdown("""
| Layer | Technology |
|---|---|
| UI | Streamlit |
| Orchestration | LangGraph (state, conditional routing, parallel fan-out, interrupt, checkpointer) |
| LLM access | LangChain + OpenRouter (fast vs reasoning model tiering) |
| RAG | LlamaIndex + LanceDB + FastEmbed (local embeddings) |
| Observability | LangSmith tracing + in-app token/cost trace |
| Storage | SQLite (incident history, LLM response cache) |
| Integrations | Jira Cloud REST API v3, Slack incoming webhooks |
""")


def main() -> None:
    overrides = sidebar()
    st.markdown('<div class="op-hero"><h1>🛰️ OpsPilot AI</h1>'
                '<p>From raw logs to root cause, fixes, Jira and Slack - powered by collaborating AI agents.</p></div>',
                unsafe_allow_html=True)
    t1, t2, t3, t4 = st.tabs(["🚀 Analyze", "🗂️ History", "🧪 Evals", "🏗️ Architecture"])
    with t1:
        page_analyze(overrides)
    with t2:
        page_history()
    with t3:
        page_evals()
    with t4:
        page_architecture()


main()
