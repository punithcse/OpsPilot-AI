"""OpsPilot AI - Streamlit dashboard.  Run:  streamlit run app.py"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import queue
import re
import threading
import time
from html import escape

import streamlit as st

st.set_page_config(page_title="OpsPilot AI - Incident Intelligence", page_icon="🛰️", layout="wide")

# Streamlit Cloud secrets -> environment (before anything reads settings). Locally there is usually no
# secrets.toml and Streamlit raises; that's expected, because .env provides the settings instead.
with contextlib.suppress(Exception):
    for _k, _v in st.secrets.items():
        if isinstance(_v, (str, int, float, bool)):
            os.environ.setdefault(_k, str(_v))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402

from config import (  # noqa: E402
    EVALS_DIR, FAST_MODEL_CHOICES, REASONING_MODEL_CHOICES, SAMPLE_LOGS_DIR, get_settings,
)
from orchestration.graph import (  # noqa: E402
    build_graph, is_waiting_for_approval, prepare_input, resume, total_cost, total_tokens,
)
from llm import client as llm_client  # noqa: E402
from rag import retriever  # noqa: E402
from storage import history  # noqa: E402
from ui import components as ui  # noqa: E402
from ui.report import postmortem_markdown  # noqa: E402
from ui.theme import CSS, LEVEL_COLORS, SEVERITY_DOT, VIOLET  # noqa: E402

MAX_BYTES = 20 * 1024 * 1024
SAMPLES = {  # file -> (icon, title, subtitle)
    "db_pool_exhaustion.log": ("🛒", "Checkout outage", "DB pool exhausted after a release"),
    "k8s_oom_crashloop.log": ("☸️", "Pods crashing", "OOMKilled recommendations · JSON"),
    "tls_cert_expiry.log": ("🔐", "Payments failing", "Expired partner TLS certificate"),
    "disk_full.log": ("💾", "Orders failing", "Disk full · key=value logs"),
    "api_rate_limit.log": ("📧", "Emails failing", "Third-party API rate limits"),
    "auth_failure_with_injection.log": ("🛡️", "Auth failures", "Includes a prompt-injection attempt"),
    "bad_deploy_null_pointer.log": ("🚢", "Cart errors", "NullPointerException after v3.8.0"),
    "redis_cache_outage.log": ("🧠", "Logins failing", "Redis cache outage"),
    "slow_query_missing_index.log": ("🐢", "Slow queries", "Missing index after a migration"),
    "healthy_service.log": ("✅", "Healthy service", "Normal traffic, no incident"),
}

st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ cached resources & data
@st.cache_resource(show_spinner=False)
def get_graph():
    return build_graph()


@st.cache_resource(show_spinner=False)
def start_knowledge_base() -> threading.Thread:
    """Load the embedding model and runbook index in the background (about 8 s on a cold start), so the
    page shows immediately. If someone clicks Analyze before it's ready, retrieval simply waits for it."""
    thread = threading.Thread(target=retriever.warm_up, name="knowledge-base-warmup", daemon=True)
    thread.start()
    return thread


@st.cache_data(ttl=120, show_spinner=False)
def load_incidents() -> list[dict]:
    return history.list_incidents(limit=200)


@st.cache_data(show_spinner=False, max_entries=64)
def load_report(incident_id: str) -> dict | None:
    return history.get_incident_report(incident_id)


@st.cache_data(show_spinner=False)
def load_evals(mtime: float) -> dict:  # keyed on file mtime so a new run shows up immediately
    return json.loads((EVALS_DIR / "results.json").read_text(encoding="utf-8"))


def history_changed() -> None:
    load_incidents.clear()
    load_report.clear()


def session() -> dict:
    ss = st.session_state
    ss.setdefault("costs", {})     # incident id -> AI cost (this browser session)
    ss.setdefault("elapsed", {})   # incident id -> wall-clock analysis time
    return ss


# ------------------------------------------------------------------ sidebar
def own_key_ref() -> str | None:
    """Registers the visitor's own OpenRouter key (if any) for this session and returns its reference.
    Only the reference travels with the analysis; the key itself stays in server memory."""
    ss = st.session_state
    key = (ss.get("own_key") or "").strip()
    fingerprint = hashlib.sha256(key.encode()).hexdigest() if key else None
    if fingerprint != ss.get("own_key_fp"):
        llm_client.forget_user_key(ss.pop("own_key_ref", None))
        ss["own_key_fp"] = fingerprint
        if key.startswith("sk-or-"):
            ss["own_key_ref"] = llm_client.register_user_key(key)
    return ss.get("own_key_ref")


def ai_runs_last_hour() -> int:
    ss = session()
    ss["ai_runs"] = [t for t in ss.setdefault("ai_runs", []) if time.time() - t < 3600]
    return len(ss["ai_runs"])


def sidebar():
    s = get_settings()
    start_knowledge_base()
    rag = retriever.backend().lower()
    rag_status = ("vector search", "#34D399") if "vector" in rag else ("keyword", "#FBBF24") if "keyword" in rag \
        else ("loading…", "#64748B")
    key_ref = own_key_ref()
    ai_on = s.llm_enabled or bool(key_ref)
    with st.sidebar:
        st.markdown('<p class="op-brand">🛰️ OpsPilot AI</p><p class="op-brand-sub">Multi-agent incident intelligence</p>',
                    unsafe_allow_html=True)
        on, off, warn = "#34D399", "#64748B", "#FBBF24"
        llm_detail = "your key" if key_ref else "OpenRouter" if s.llm_enabled else "rule-based mode"
        st.markdown(ui.status_grid([
            ("LLM", llm_detail, on if ai_on else warn),
            ("RAG", *rag_status),
            ("Jira", "connected" if s.jira_enabled else "preview only", on if s.jira_enabled else off),
            ("Slack", "connected" if s.slack_enabled else "preview only", on if s.slack_enabled else off),
            ("LangSmith", "tracing" if s.langsmith_enabled else "off", on if s.langsmith_enabled else off),
            ("Guardrails", "redaction · HITL", on),
        ]), unsafe_allow_html=True)

        stats_slot = st.empty()  # filled at the end of the run, so it includes this run's cost

        key_title = "Optional: use your own OpenRouter key" if s.llm_enabled else "Add an OpenRouter key to turn on AI"
        with st.expander(key_title, icon=":material/key:", expanded=bool(st.session_state.get("own_key"))):
            if s.llm_enabled:
                st.caption("Not needed: AI is already included. Add a key only if you want unlimited analyses.")
            st.text_input("OpenRouter API key", type="password", key="own_key", placeholder="sk-or-...",
                          label_visibility="collapsed")
            entered = (st.session_state.get("own_key") or "").strip()
            if entered and not key_ref:
                st.caption(":orange[That doesn't look like an OpenRouter key (it should start with sk-or-).]")
            elif key_ref:
                st.caption(":green[Using your key: unlimited AI analyses, billed to your OpenRouter account.]")
            st.caption("Used only for this browser session. It's never saved, logged or shown again. "
                       "Get a key at openrouter.ai.")

        with st.expander("Model routing", icon=":material/tune:"):
            fast_opts = list(dict.fromkeys([s.fast_model, *FAST_MODEL_CHOICES]))
            reason_opts = list(dict.fromkeys([s.reasoning_model, *REASONING_MODEL_CHOICES]))
            fast = st.selectbox("Fast model: triage and checklist", fast_opts, disabled=not ai_on)
            reasoning = st.selectbox("Reasoning model: root cause and fixes", reason_opts, disabled=not ai_on)
            st.caption("Parsing, grouping, redaction and retrieval run without an LLM. "
                       "Identical prompts are answered from cache at $0.")
        st.session_state["overrides"] = {"fast_model": fast, "reasoning_model": reasoning, "key_ref": key_ref}
    return stats_slot


def ai_quota_html() -> str:
    """Sidebar line telling a visitor how many fresh AI analyses they have left (only when a limit is set)."""
    s = get_settings()
    if st.session_state.get("own_key_ref") or not s.llm_enabled:
        return ""
    if s.daily_budget_usd and llm_client.host_spend_today() >= s.daily_budget_usd:
        return ('<div class="op-quota warn">Today\'s AI budget is used up. Previously analysed logs still get their '
                'cached AI answers; anything new uses rule-based analysis, or add your own key.</div>')
    if not s.ai_limit_per_hour:
        return '<div class="op-quota ok"><b>✓ AI included</b>: no sign-up or API key needed.</div>'
    left = max(s.ai_limit_per_hour - ai_runs_last_hour(), 0)
    if left == 0:
        return (f'<div class="op-quota warn"><b>0 of {s.ai_limit_per_hour}</b> free AI analyses left this hour. '
                'New logs now use rule-based analysis; add your own key below for unlimited.</div>')
    return (f'<div class="op-quota ok"><b>✓ AI included</b>: no API key needed. <b>{left} of {s.ai_limit_per_hour}</b> '
            'free AI analyses left this hour (repeat analyses are cached and free).</div>')


# ------------------------------------------------------------------ live analysis
def run_analysis(text: str, filename: str, slot) -> bool:
    """Runs the agent graph in a worker thread and animates the pipeline while it works."""
    graph = get_graph()
    s = get_settings()
    overrides = dict(st.session_state.get("overrides") or {})
    on_host_key = not overrides.get("key_ref")
    if on_host_key and s.ai_limit_per_hour and ai_runs_last_hour() >= s.ai_limit_per_hour:
        overrides["cache_only"] = True  # cached AI answers still allowed, new AI calls are not
    initial = prepare_input(text, filename, overrides)
    incident_id = initial["incident_id"]
    config = {"configurable": {"thread_id": incident_id}, "run_name": f"OpsPilot {incident_id}"}
    events: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            for update in graph.stream(initial, config, stream_mode="updates"):
                events.put(("update", update))
        except Exception as exc:  # surfaced in the UI below
            events.put(("error", exc))
        finally:
            events.put(("done", None))

    pipe = ui.Pipeline()
    for entry in initial["trace"]:
        pipe.apply(entry)
    with slot.container():
        head, chips, feed = st.empty(), st.empty(), st.empty()
    started = time.perf_counter()
    threading.Thread(target=worker, daemon=True).start()

    last_chips, error, finished = "", None, False
    while not finished:
        try:
            kind, payload = events.get(timeout=0.2)
        except queue.Empty:
            kind, payload = "tick", None
        if kind == "update":
            for node, data in payload.items():
                if node == "__interrupt__":
                    pipe.waiting_for_human()
                elif node == "finalize" and not st.session_state.get("_incident_seen"):
                    pipe.skip_rest()
                for entry in (data.get("trace", []) if isinstance(data, dict) else []):
                    pipe.apply(entry)
                if node == "log_intelligence" and isinstance(data, dict):
                    st.session_state["_incident_seen"] = bool((data.get("triage") or {}).get("is_incident"))
        elif kind == "error":
            error = payload
        elif kind == "done":
            finished = True
        elapsed = time.perf_counter() - started
        head.markdown(ui.pipeline_head("Agents are investigating…" if not finished else "Investigation complete",
                                       f"{elapsed:.1f}s"), unsafe_allow_html=True)
        html = pipe.chips_html(running=not finished)
        if html != last_chips:  # only re-render chips on change so the animations stay smooth
            chips.markdown(html, unsafe_allow_html=True)
            feed.markdown(pipe.feed_html(), unsafe_allow_html=True)
            last_chips = html
    st.session_state.pop("_incident_seen", None)

    if error is not None:
        slot.error(f"The analysis stopped unexpectedly: {type(error).__name__}: {str(error)[:300]}")
        return False
    ss = session()
    result = graph.get_state(config).values
    ss["config"], ss["result"] = config, result
    ss["elapsed"][incident_id] = time.perf_counter() - started
    ss["costs"][incident_id] = total_cost(result)
    if on_host_key and total_cost(result) > 0:  # a fresh (uncached) AI analysis on the host's key
        ss.setdefault("ai_runs", []).append(time.time())
    history_changed()
    return True


def request_run(text: str, name: str) -> None:
    st.session_state["run_request"] = (text, name)


def request_sample(name: str) -> None:
    request_run((SAMPLE_LOGS_DIR / name).read_text(encoding="utf-8"), name)


def request_upload() -> None:
    up = st.session_state.get("upload")
    if up is None:
        st.session_state["input_error"] = "Choose a log file first."
        return
    data = up.getvalue()
    if len(data) > MAX_BYTES:
        st.session_state["input_error"] = "That file is larger than 20 MB. Upload an excerpt around the incident window."
    elif not data.strip():
        st.session_state["input_error"] = "That file is empty."
    else:
        request_run(data.decode("utf-8", errors="replace"), up.name)


def request_paste() -> None:
    text = st.session_state.get("pasted", "")
    if len(text.strip().splitlines()) < 2:
        st.session_state["input_error"] = "Paste at least a few log lines."
    else:
        request_run(text, "pasted-logs.log")


def new_analysis() -> None:
    for k in ("result", "config"):
        st.session_state.pop(k, None)


# ------------------------------------------------------------------ result views
def timeline_chart(summary: dict) -> None:
    rows = summary.get("timeline") or []
    if not rows:
        st.caption("No timestamps found, so there is no timeline for this log.")
        return
    df = pd.DataFrame(rows).melt(id_vars="minute", var_name="level", value_name="events")
    df = df[df["events"] > 0]
    minutes = {r["minute"] for r in rows}
    x = alt.X("minute:O", title=None, sort=sorted(minutes),
              axis=alt.Axis(labelExpr="substring(datum.value, 11, 16)", labelAngle=0, labelOverlap=True))
    bars = alt.Chart(df).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
        x=x, y=alt.Y("events:Q", title=None),
        color=alt.Color("level:N", scale=alt.Scale(domain=list(LEVEL_COLORS), range=list(LEVEL_COLORS.values())),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=["minute", "level", "events"])
    layers = [bars]
    marks = []
    for c in (summary.get("change_events") or [])[:3]:
        if c.get("timestamp") and c["timestamp"][:16] in minutes:
            marks.append({"minute": c["timestamp"][:16], "label": "change", "color": VIOLET, "msg": c["message"][:120]})
    first_err = next((r["minute"] for r in rows if r.get("ERROR", 0) + r.get("CRITICAL", 0) > 0), None)
    if first_err:
        marks.append({"minute": first_err, "label": "first error", "color": "#F87171", "msg": "First ERROR/CRITICAL event"})
    # marker lines sit on the left edge of their minute (between bars), and their labels extend left over the
    # quieter pre-incident bars, so a red label is never drawn on top of a red error bar
    edge = alt.X("minute:O", sort=sorted(minutes), bandPosition=0)
    for i, m in enumerate(marks):
        mdf = pd.DataFrame([m])
        layers.append(alt.Chart(mdf).mark_rule(strokeDash=[5, 3], strokeWidth=2, color=m["color"])
                      .encode(x=edge, tooltip=["label", "msg"]))
        layers.append(alt.Chart(mdf).mark_text(align="right", dx=-5, fontSize=11, fontWeight="bold", color=m["color"])
                      .encode(x=edge, y=alt.value(8 + 14 * i), text="label"))
    st.altair_chart(alt.layer(*layers).properties(height=230), width="stretch")


def view_evidence(state: dict) -> None:
    s, rc = state["summary"], state["root_cause"]
    st.markdown('<div class="op-section">Timeline</div>', unsafe_allow_html=True)
    timeline_chart(s)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown('<div class="op-section">Evidence from the logs</div>', unsafe_allow_html=True)
        if rc.get("evidence"):
            change_lines = {c["line"] for c in s.get("change_events") or []}
            st.markdown(ui.evidence_html(rc["evidence"], change_lines), unsafe_allow_html=True)
        else:
            st.caption("No verified evidence lines.")
        if rc.get("evidence_dropped"):
            st.caption(f"🛡️ The guardrail removed {rc['evidence_dropped']} citation(s) that did not match real log lines.")
    with right:
        st.markdown('<div class="op-section">How the agent reasoned</div>', unsafe_allow_html=True)
        st.write(rc.get("reasoning", "-"))
        st.markdown('<div class="op-section">Symptoms, not the cause</div>', unsafe_allow_html=True)
        st.markdown("\n".join(f"- {x}" for x in rc.get("symptoms") or ["-"]))
        st.markdown('<div class="op-section">Contributing factors</div>', unsafe_allow_html=True)
        st.markdown("\n".join(f"- {x}" for x in rc.get("contributing_factors") or ["-"]))
        if rc.get("alternative_hypotheses"):
            with st.expander("Alternative hypotheses considered"):
                for a in rc["alternative_hypotheses"]:
                    st.markdown(f"- **{a['hypothesis']}**: {a['why_less_likely']}")

    with st.expander(f"Error patterns ({s.get('unique_signatures', 0)} found, similar messages grouped)"):
        if s.get("signatures"):
            st.dataframe(pd.DataFrame(s["signatures"])[["level", "category", "count", "first_seen", "services", "signature"]],
                         hide_index=True, width="stretch",
                         column_config={"count": st.column_config.NumberColumn("count", width="small"),
                                        "signature": st.column_config.TextColumn("pattern", width="large")})
        if s.get("categories"):
            st.dataframe(pd.DataFrame(s["categories"])[["category", "count", "error_count", "first_seen", "is_symptom"]],
                         hide_index=True, width="stretch")


@st.fragment
def checklist(cb: dict, incident_id: str, prefix: str) -> None:
    progress = st.empty()
    phases = cb.get("phases") or []
    keys: list[str] = []
    for pi, phase in enumerate(phases):
        with st.container(border=True):
            st.markdown(f'<div class="op-section" style="margin:0">{pi + 1}. {phase["name"]}</div>', unsafe_allow_html=True)
            for si, step in enumerate(phase["steps"]):
                key = f"{prefix}-chk-{incident_id}-{pi}-{si}"
                keys.append(key)
                st.checkbox(step, key=key)
    done = sum(bool(st.session_state.get(k)) for k in keys)
    progress.progress(done / max(len(keys), 1), text=f"{done} of {len(keys)} steps done")


def view_fix_plan(state: dict, prefix: str) -> None:
    plan, cb = state["remediation"], state["cookbook"]
    groups = [("immediate", "Do now", "#F87171"), ("short-term", "Next", "#FBBF24"), ("long-term", "Later", "#4F8BF9")]
    risk_color = {"low": "#34D399", "medium": "#FBBF24", "high": "#F87171"}
    n = 0
    for prio, heading, color in groups:
        recs = [r for r in plan["recommendations"] if r["priority"] == prio]
        if not recs:
            continue
        st.markdown(f'<div class="op-section" style="color:{color}">{heading}</div>', unsafe_allow_html=True)
        for r in recs:
            n += 1
            with st.container(border=True):
                st.markdown(f"**{n}. {r['title']}** &nbsp;" + ui.pill(f"risk: {r['risk']}", risk_color.get(r["risk"], "#94A3B8")),
                            unsafe_allow_html=True)
                st.write(r["action"])
                st.caption(f"Why: {r['rationale']}  ·  Source: {r['source']}")
                if r.get("commands"):
                    st.code("\n".join(r["commands"]), language="bash")
    st.caption("⚠️ Commands are suggestions for a human operator. OpsPilot never changes infrastructure itself.")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown('<div class="op-section">Rollback plan</div>', unsafe_allow_html=True)
        st.write(plan.get("rollback_plan", "-"))
    with c2:
        st.markdown('<div class="op-section">How to verify recovery</div>', unsafe_allow_html=True)
        st.markdown("\n".join(f"- {v}" for v in plan.get("verification_steps", [])) or "-")

    st.divider()
    head_l, head_r = st.columns([3, 1], vertical_alignment="center")
    head_l.markdown(f"#### ✅ Runbook checklist\n<span class='op-muted'>{escape(cb['title'])}</span>", unsafe_allow_html=True)
    head_r.download_button("Download checklist", cb["markdown"], file_name=f"{state.get('incident_id', 'incident')}-runbook.md",
                           mime="text/markdown", key=f"{prefix}-dl-book", on_click="ignore",
                           icon=":material/download:", width="stretch")
    checklist(cb, state.get("incident_id", "incident"), prefix)
    st.info(f"📣 Stakeholder update: {cb['communication_note']}")


def view_knowledge(k: dict) -> None:
    st.caption(f"Retrieval: **{k['backend']}** · query: _{k['query'][:160]}_")
    for d in k["documents"]:
        with st.expander(f"📘 {d['title']}  ·  `{d['source']}`  ·  relevance {d['score']}"):
            st.markdown(d["text"])
    st.markdown('<div class="op-section">Similar past incidents</div>', unsafe_allow_html=True)
    if k.get("similar_incidents"):
        st.dataframe(pd.DataFrame(k["similar_incidents"]), hide_index=True, width="stretch")
    else:
        st.caption("No earlier incidents with this root-cause category yet. OpsPilot remembers every analysis.")


def view_integrations(state: dict, waiting: bool) -> None:
    if waiting:
        st.info("These are drafts. Nothing is sent until you approve it in the incident brief above.", icon="✋")
    jr, sr = state.get("jira_result") or {}, state.get("slack_result") or {}
    for res, name in ((jr, "Jira"), (sr, "Slack")):
        if res.get("status") == "error":
            st.error(f"{name}: {res.get('reason')}")
        elif res.get("status") == "skipped":
            st.caption(f"{name}: {res.get('reason')}")
    with st.container(key="wrap-integrations"):  # side by side when wide, stacked when narrow (CSS)
        c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### 🎫 Jira ticket")
        d = state["jira_draft"]
        with st.container(border=True):
            if jr.get("status") == "created":
                st.success(f"Created [{jr['key']}]({jr['url']})")
            st.markdown(f"**{d['summary']}**")
            st.markdown(ui.pill(f"priority: {d['priority']}", "#FB923C") + "".join(ui.pill(label, "#94A3B8") for label in d["labels"]),
                        unsafe_allow_html=True)
            for heading, body in d["sections"][:4]:
                st.markdown(f"**{heading}**")
                if isinstance(body, list):
                    st.markdown("\n".join(f"- {b}" for b in body[:5]))
                else:
                    st.write(body)
    with c2:
        st.markdown("#### 💬 Slack alert")
        with st.container(border=True):
            if sr.get("status") == "sent":
                st.success("Sent to Slack")
            st.markdown(ui.slack_html(state["slack_draft"]), unsafe_allow_html=True)
            st.caption("Preview of the message as it will appear in Slack.")


def view_under_the_hood(state: dict) -> None:
    s = get_settings()
    trace = state.get("trace", [])
    red = state.get("redaction") or {"total": 0, "by_type": {}}
    c = st.columns(4)
    c[0].metric("Total tokens", f"{total_tokens(state):,}")
    c[1].metric("AI cost", f"${total_cost(state):.4f}")
    c[2].metric("Answers from cache", sum(1 for t in trace if t.get("mode") == "llm (cached)"))
    c[3].metric("Secrets redacted", red["total"])

    if trace:
        df = pd.DataFrame(trace)
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.markdown('<div class="op-section">Agent trace</div>', unsafe_allow_html=True)
            df["mode"] = df["mode"].map(ui.mode_label)
            st.dataframe(df[["at", "agent", "mode", "model", "input_tokens", "output_tokens", "cost_usd", "duration_s", "detail"]],
                         hide_index=True, width="stretch", height=320,
                         column_config={"cost_usd": st.column_config.NumberColumn("cost", format="$%.5f"),
                                        "duration_s": st.column_config.NumberColumn("time", format="%.2fs"),
                                        "input_tokens": st.column_config.NumberColumn("in"),
                                        "output_tokens": st.column_config.NumberColumn("out"),
                                        "detail": st.column_config.TextColumn("detail", width="large")})
        with right:
            st.markdown('<div class="op-section">Time per agent</div>', unsafe_allow_html=True)
            agg = df.groupby("agent", as_index=False, sort=False)["duration_s"].sum()
            st.altair_chart(alt.Chart(agg).mark_bar(cornerRadiusEnd=3, color="#4F8BF9").encode(
                x=alt.X("duration_s:Q", title="seconds"), y=alt.Y("agent:N", sort="-x", title=None),
                tooltip=["agent", "duration_s"]).properties(height=280), width="stretch")
    if s.langsmith_enabled:
        st.markdown(f"🔎 Full traces in LangSmith project **{s.langsmith_project}**: https://smith.langchain.com")

    st.markdown('<div class="op-section">Security and safety</div>', unsafe_allow_html=True)
    sc1, sc2 = st.columns([2, 3], gap="large")
    with sc1:
        if red["by_type"]:
            st.dataframe(pd.DataFrame([{"type": k, "count": v} for k, v in red["by_type"].items()]),
                         hide_index=True, width="stretch")
        else:
            st.caption("No sensitive values found in this log.")
    with sc2:
        st.markdown("""
- **Redaction first:** secrets, tokens, passwords, emails, IPs and card numbers are masked before the log reaches any agent, the LLM, Jira or Slack.
- **Prompt-injection defence:** log text is treated as untrusted data and never followed as instructions.
- **Hallucination guardrail:** cited log lines are checked against the real file; invented ones are removed and confidence is lowered.
- **Human in the loop:** Jira and Slack need explicit approval (LangGraph interrupt). Commands are never executed.
""")


@st.fragment
def approval_panel(prefix: str) -> None:
    s = get_settings()
    with st.container(border=True):
        c1, c2, c3, c4, c5 = st.columns([3.1, 1.25, 1.25, 1.5, 1], vertical_alignment="center")
        c1.markdown("**✋ Your approval is needed**<br><span class='op-muted' style='font-size:.85rem'>"
                    "Nothing leaves OpsPilot until you approve it.</span>", unsafe_allow_html=True)
        want_jira = c2.toggle("Jira ticket", value=True, key=f"{prefix}-want-jira",
                              help=None if s.jira_enabled else "Jira isn't configured, so this will be skipped")
        want_slack = c3.toggle("Slack alert", value=True, key=f"{prefix}-want-slack",
                               help=None if s.slack_enabled else "Slack isn't configured, so this will be skipped")
        approve = c4.button("Approve and send", type="primary", width="stretch", key=f"{prefix}-approve",
                            disabled=not (want_jira or want_slack))
        decline = c5.button("Decline", width="stretch", key=f"{prefix}-decline")
    if approve or decline:
        decision = {"jira": want_jira and approve, "slack": want_slack and approve, "by": "on-call engineer"}
        label = "Creating the Jira ticket and sending the Slack alert…" if approve else "Recording your decision…"
        with st.spinner(label):
            ss = session()
            ss["result"] = resume(get_graph(), ss["config"], decision)
            ss["costs"][ss["result"]["incident_id"]] = total_cost(ss["result"])
        history_changed()
        st.rerun()


def render_results(state: dict, waiting: bool, *, readonly: bool = False, prefix: str = "live",
                   pipe_slot=None, elapsed: float | None = None) -> None:
    pipe = ui.pipeline_from_state(state, waiting)
    title = ("Waiting for your approval" if waiting else
             "Investigation complete" if state["triage"].get("is_incident") else "Checked: no incident")
    took = f"{elapsed:.1f}s · " if elapsed is not None else ""
    pipe_html = ui.pipeline_head(title, f"{took}{len(state.get('trace', []))} steps") + pipe.chips_html(running=False)
    (pipe_slot or st).markdown(pipe_html, unsafe_allow_html=True)

    details = " ".join(t.get("detail", "") for t in state.get("trace", []))
    if not readonly and ("hourly AI limit" in details or "AI budget is used up" in details):
        st.info("This analysis used rule-based agents because the free AI allowance is used up. "
                "Add your own OpenRouter key in the sidebar for unlimited AI analyses.", icon="🔑")
    elif (not readonly and (state.get("overrides") or {}).get("key_ref")
          and re.search(r"AuthenticationError|\b401\b|PermissionDenied|\b402\b", details)):
        st.warning("OpenRouter rejected your key (or it has no credit), so this analysis used rule-based agents. "
                   "Check the key under **Use your own OpenRouter key** in the sidebar.", icon="🔑")
    rca_mode = next((ui.mode_label(t.get("mode")) for t in state.get("trace", []) if t.get("agent") == "Root Cause Agent"), "-")
    st.markdown(ui.brief_html(state, elapsed, total_cost(state), rca_mode), unsafe_allow_html=True)
    if waiting and not readonly:
        approval_panel(prefix)

    if not state["triage"].get("is_incident"):
        timeline_chart(state["summary"])
        return

    tabs = st.tabs(["🎯 Evidence", "🛠️ Fix plan", "📚 Knowledge", "🎫 Jira & Slack", "🧠 Under the hood"])
    with tabs[0]:
        view_evidence(state)
    with tabs[1]:
        view_fix_plan(state, prefix)
    with tabs[2]:
        view_knowledge(state["knowledge"])
    with tabs[3]:
        view_integrations(state, waiting and not readonly)
    with tabs[4]:
        view_under_the_hood(state)


# ------------------------------------------------------------------ pages
def landing() -> None:
    st.markdown("""
<div class="op-hero op-fade">
  <h1>From raw logs to root cause in seconds</h1>
  <p>Seven AI agents read your logs, find the root cause with evidence, plan the fix, and draft the Jira ticket and Slack alert. You approve what gets sent.</p>
</div>
<div class="op-steps op-fade">
  <div class="op-step"><span class="op-num">1</span><b>Give it logs</b><span>Pick a sample, upload a file or paste lines. Secrets are redacted first.</span></div>
  <div class="op-step"><span class="op-num">2</span><b>Agents investigate</b><span>They find the root cause with evidence, search the runbooks and plan the fix.</span></div>
  <div class="op-step"><span class="op-num">3</span><b>You approve</b><span>One click creates the Jira ticket and sends the Slack alert.</span></div>
</div>""", unsafe_allow_html=True)

    if get_settings().llm_enabled:
        st.markdown('<div class="op-ready">✓ Ready to use: AI is included, so there\'s no sign-up or API key to add. '
                    'Pick a sample below to start.</div>', unsafe_allow_html=True)
    source = st.segmented_control("Source", ["Sample incidents", "Upload a file", "Paste logs"], default="Sample incidents",
                                  key="source", label_visibility="collapsed")
    err = st.session_state.pop("input_error", None)
    if err:
        st.error(err)

    if source in ("Upload a file", "Paste logs"):
        privacy_note()
    if source == "Upload a file":
        st.file_uploader("Log file", type=["log", "txt", "json", "jsonl"], key="upload",
                         help="Plain text, key=value or JSON-lines logs, up to 20 MB")
        up = st.session_state.get("upload")
        if up is not None:
            lines = up.getvalue().decode("utf-8", errors="replace").splitlines()
            with st.expander(f"Preview: {up.name} ({len(lines):,} lines)"):
                st.code("\n".join(lines[:30]), language="log")
        st.button("Analyze file", type="primary", icon=":material/rocket_launch:", on_click=request_upload)
    elif source == "Paste logs":
        st.text_area("Logs", key="pasted", height=220, label_visibility="collapsed",
                     placeholder="2026-11-28T10:04:03Z ERROR checkout-api HikariPool-1 - Connection is not available, request timed out")
        st.button("Analyze logs", type="primary", icon=":material/rocket_launch:", on_click=request_paste)
    else:
        files = list(SAMPLES)
        with st.container(key="samples"):  # CSS makes this row of cards wrap responsively
            cols = st.columns(len(files))
            for col, name in zip(cols, files, strict=True):
                icon, title, sub = SAMPLES[name]
                with col.container(border=True):
                    st.markdown(f'<div class="op-card-t">{icon} {title}</div><div class="op-card-s">{sub}</div>',
                                unsafe_allow_html=True)
                    st.button("Analyze", key=f"sample-{name}", on_click=request_sample, args=(name,),
                              type="primary" if name == "db_pool_exhaustion.log" else "secondary",
                              width="stretch")
        st.caption("Tip: **Checkout outage** shows the whole flow, including the Jira ticket and Slack alert.")


def privacy_note() -> None:
    """Honest note shown before anyone uploads or pastes their own logs."""
    ai_on = get_settings().llm_enabled or bool(st.session_state.get("own_key_ref"))
    where = ("then sent to an AI provider (OpenRouter) for analysis" if ai_on
             else "then analysed here with rule-based agents (no AI provider is used)")
    st.caption(f"🔒 Secrets, passwords, emails and IP addresses are redacted first; the redacted log is {where}. "
               "Redaction is best-effort, so please don't upload confidential production logs to this public demo.")


def page_analyze() -> None:
    ss = session()
    req = ss.pop("run_request", None)
    if req:
        new_analysis()
    result = ss.get("result")
    if not req and not result:
        # One top-level block: when a run starts, a different element type takes index 0 and
        # replaces the whole landing at once, so no leftover sample cards linger during the run.
        with st.container():
            landing()
        return

    bar, pipe_slot = st.empty(), st.empty()
    if req:
        text, name = req
        bar.markdown(f'<div class="op-muted">Analyzing <b>{name}</b> · {len(text.splitlines()):,} lines</div>',
                     unsafe_allow_html=True)
        if not run_analysis(text, name, pipe_slot):
            st.button("Start over", on_click=new_analysis)
            return
        result = ss["result"]

    waiting = is_waiting_for_approval(get_graph(), ss["config"])
    with bar.container():
        c1, c2, c3 = st.columns([5, 1.6, 1.4], vertical_alignment="center")
        status = "awaiting approval" if waiting else result.get("status", "")
        c1.markdown(f'<span class="op-muted">Incident</span> <b>{result["incident_id"]}</b> '
                    f'<span class="op-muted">· {result.get("filename")} · {status}</span>', unsafe_allow_html=True)
        c2.download_button("Export postmortem", postmortem_markdown(result, total_cost(result)),
                           file_name=f"{result['incident_id']}-postmortem.md", mime="text/markdown",
                           on_click="ignore", icon=":material/description:", width="stretch")
        c3.button("New analysis", on_click=new_analysis, icon=":material/add:", width="stretch")
    render_results(result, waiting, pipe_slot=pipe_slot, elapsed=ss["elapsed"].get(result["incident_id"]))


def page_history() -> None:
    rows = load_incidents()
    st.markdown("### 🗂️ Incident history")
    if not rows:
        st.info("No incidents yet. Analyze one and it will appear here, with its full report.")
        if st.button("Analyze an incident", type="primary"):
            st.switch_page(PAGES["analyze"])
        return
    df = pd.DataFrame(rows)
    c = st.columns(4)
    c[0].metric("Incidents", len(df))
    c[1].metric("P1 incidents", int((df["severity"] == "P1").sum()))
    c[2].metric("Jira tickets", int(df["jira_key"].notna().sum()))
    c[3].metric("Total AI spend", f"${df['cost_usd'].fillna(0).sum():.3f}")

    f1, f2, f3 = st.columns([2, 2, 3], vertical_alignment="bottom")
    sev = f1.pills("Severity", ["P1", "P2", "P3", "P4"], selection_mode="multi", key="hist-sev")
    cats = ["All"] + sorted(x for x in df["category"].dropna().unique())
    cat = f2.selectbox("Root cause", cats, key="hist-cat")
    q = f3.text_input("Search", placeholder="title or file name", key="hist-q")
    view = df
    if sev:
        view = view[view["severity"].isin(sev)]
    if cat != "All":
        view = view[view["category"] == cat]
    if q:
        mask = view["title"].fillna("").str.contains(q, case=False, regex=False) | \
            view["filename"].fillna("").str.contains(q, case=False, regex=False)
        view = view[mask]

    table = view.assign(
        sev=view["severity"].map(lambda x: f"{SEVERITY_DOT.get(x, '⚪')} {x or '-'}"),
        when=pd.to_datetime(view["created_at"], errors="coerce"),
        conf=(view["confidence"].fillna(0) * 100).round(),
        slack=view["slack_sent"].astype(bool),
        jira_url=view["jira_url"].fillna(""),
    )[["sev", "title", "category", "conf", "when", "jira_url", "slack", "cost_usd", "filename", "id"]]
    st.caption("Select a row to open its full report.")
    event = st.dataframe(
        table, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="hist-table",
        column_config={
            "sev": st.column_config.TextColumn("Sev", width="small"),
            "title": st.column_config.TextColumn("Incident", width="large"),
            "category": "Root cause",
            "conf": st.column_config.ProgressColumn("Confidence", min_value=0, max_value=100, format="%d%%"),
            "when": st.column_config.DatetimeColumn("When", format="MMM D, HH:mm"),
            "jira_url": st.column_config.LinkColumn("Jira", display_text=r"browse/(.*)$"),
            "slack": st.column_config.CheckboxColumn("Slack"),
            "cost_usd": st.column_config.NumberColumn("AI cost", format="$%.4f"),
            "filename": "Log file", "id": "ID",
        })
    picked = event.selection.rows if event and event.selection else []
    if not picked:
        by_cat = df.groupby("category", as_index=False).size().rename(columns={"size": "incidents"})
        st.markdown('<div class="op-section">Incidents by root cause</div>', unsafe_allow_html=True)
        st.altair_chart(alt.Chart(by_cat).mark_bar(cornerRadiusEnd=3, color="#4F8BF9").encode(
            x=alt.X("incidents:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
            y=alt.Y("category:N", sort="-x", title=None),
            tooltip=["category", "incidents"]).properties(height=34 * len(by_cat) + 40),  # height includes the axes
            width="stretch")
        return
    incident_id = table.iloc[picked[0]]["id"]
    report = load_report(incident_id)
    st.divider()
    if report and report.get("summary") and report.get("triage"):
        st.markdown(f'<span class="op-muted">Report</span> <b>{incident_id}</b> '
                    f'<span class="op-muted">· {report.get("filename")} · {report.get("status", "")}</span>',
                    unsafe_allow_html=True)
        render_results(report, waiting=False, readonly=True, prefix="hist")
    else:
        st.caption("This incident has no stored report.")


def page_evals() -> None:
    st.markdown("### 🧪 Evaluation suite")
    st.caption("Runs every labelled scenario in `evals/dataset.json` through the agent graph and scores the answers.")
    path = EVALS_DIR / "results.json"
    if st.button("Run evaluation suite", icon=":material/play_arrow:",
                 help="Uses cached answers where possible. A fully uncached run costs about $0.03 on Claude Haiku."):
        from evals.run_evals import run_evals
        with st.spinner("Running all scenarios through the agents…"):
            run_evals(st.session_state.get("overrides"))
    if not path.exists():
        st.info("No results yet. Run the suite to score the agents.")
        return
    res = load_evals(path.stat().st_mtime)
    c = st.columns(4)
    c[0].metric("Root-cause accuracy", f"{res['category_accuracy']:.0%}")
    c[1].metric("Severity accuracy", f"{res['severity_accuracy']:.0%}")
    c[2].metric("Evidence verified", f"{res['evidence_rate']:.0%}")
    c[3].metric("Cost of the run", f"${res['total_cost_usd']:.4f}")
    st.caption(f"Last run {res['run_at'].replace('T', ' ')} · mode: {res['mode']}")

    cases = pd.DataFrame(res["cases"])
    cases["result"] = cases["category_ok"].map({True: "correct", False: "wrong"})
    cases["confidence"] = cases["confidence"].fillna(1.0)  # healthy logs have no root cause: show as a confident "none"
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.altair_chart(alt.Chart(cases).mark_bar(cornerRadiusEnd=3).encode(
            x=alt.X("confidence:Q", title="confidence", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%")),
            y=alt.Y("file:N", title=None, sort=None, axis=alt.Axis(labelLimit=260)),
            color=alt.Color("result:N", scale=alt.Scale(domain=["correct", "wrong"], range=["#34D399", "#F87171"]),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["file", "expected", "predicted", "confidence"]).properties(height=36 * len(cases)),
            width="stretch")
    with right:
        st.dataframe(cases[["file", "expected", "predicted", "category_ok", "severity", "severity_ok", "evidence_lines", "seconds"]],
                     hide_index=True, width="stretch", height=36 * len(cases) + 38,
                     column_config={"category_ok": st.column_config.CheckboxColumn("cause ✓"),
                                    "severity_ok": st.column_config.CheckboxColumn("sev ✓"),
                                    "evidence_lines": st.column_config.NumberColumn("evidence"),
                                    "seconds": st.column_config.NumberColumn("time", format="%.1fs")})


def page_architecture() -> None:
    st.markdown("### 🏗️ How OpsPilot works")
    graph_col, side = st.columns([5, 4], gap="large")
    graph_col.graphviz_chart("""
digraph G {
  rankdir=TB; bgcolor="transparent"; nodesep=0.3; ranksep=0.32;
  node [shape=box, style="rounded,filled", fillcolor="#162033", color="#4F8BF9", fontcolor="#E6E9EF", fontname="Helvetica", fontsize=11];
  edge [color="#64748B", fontcolor="#94A3B8", fontsize=10];
  upload [label="Log upload", fillcolor="#1E293B", color="#64748B"];
  guard [label="Security Guard\\nredaction", fillcolor="#2A1720", color="#F87171"];
  log [label="1. Log Intelligence\\nparse · classify · triage"];
  rca [label="2. Root Cause\\nreasoning + guardrail"];
  kb [label="3. Knowledge\\nLlamaIndex + LanceDB"];
  rem [label="4. Remediation"];
  cook [label="5. Cookbook"];
  jira [label="6. Jira Agent"];
  slack [label="7. Notification Agent"];
  gate [label="Human approval\\ninterrupt", fillcolor="#2B2410", color="#FBBF24"];
  disp [label="Dispatch\\nJira API · Slack webhook"];
  fin [label="Finalize\\nhistory · cost", fillcolor="#1E293B", color="#64748B"];
  upload -> guard -> log;
  log -> rca [label="incident"]; log -> fin [label="healthy", style=dashed];
  rca -> kb -> rem -> cook;
  cook -> jira; cook -> slack;
  jira -> gate; slack -> gate;
  gate -> disp [label="approved"]; gate -> fin [label="declined", style=dashed];
  disp -> fin;
}
""", width="stretch")
    cards = [
        ("🛡️ Safe by design", "Secrets are redacted before any AI sees the log. Log text is never followed as instructions. "
         "Invented evidence is removed. A human approves every external action."),
        ("💸 Cost-aware", "Deterministic parsing means the LLM sees a compact summary, not thousands of lines. "
         "Cheap and strong models are routed per task, and repeated prompts cost $0."),
        ("🔁 Always works", "Every AI agent has a rule-based fallback, so analysis continues with no API key or during a "
         "provider outage. Evals measure accuracy on labelled scenarios."),
    ]
    for title, body in cards:
        with side.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(body)
    st.markdown("""
| Layer | Technology |
|---|---|
| UI | Streamlit |
| Orchestration | LangGraph (state, conditional routing, parallel fan-out, interrupt, checkpointer) |
| LLM access | LangChain + OpenRouter (fast vs reasoning model routing, tool-calling structured output) |
| RAG | LlamaIndex + LanceDB + FastEmbed (local embeddings) |
| Observability | LangSmith tracing + in-app token and cost trace |
| Storage | SQLite (incident history, LLM response cache) |
| Integrations | Jira Cloud REST API v3, Slack incoming webhooks |
""")


PAGES = {
    "analyze": st.Page(page_analyze, title="Analyze", icon=":material/troubleshoot:", default=True),
    "history": st.Page(page_history, title="History", icon=":material/history:", url_path="history"),
    "evals": st.Page(page_evals, title="Evals", icon=":material/science:", url_path="evals"),
    "architecture": st.Page(page_architecture, title="Architecture", icon=":material/account_tree:", url_path="architecture"),
}


def main() -> None:
    get_graph()
    stats_slot = sidebar()
    st.navigation(list(PAGES.values()), position="top").run()
    ss = session()
    stats_slot.markdown(
        f'<div class="op-session"><div><b>{len(ss["costs"])}</b>analysed this session</div>'
        f'<div><b>{money(sum(ss["costs"].values()))}</b>AI spend</div></div>' + ai_quota_html(), unsafe_allow_html=True)


def money(usd: float) -> str:
    """Short, readable dollar amount for the sidebar: $0, <$0.001, $0.003, $1.25."""
    if usd <= 0:
        return "$0"
    if usd < 0.001:
        return "<$0.001"
    return f"${usd:.3f}" if usd < 1 else f"${usd:.2f}"


main()
