"""HTML building blocks. Every piece of log / LLM text is escaped before it reaches the page,
so a malicious log line can never inject markup."""
from __future__ import annotations

import re
from html import escape

from ui.theme import SEVERITY

# ------------------------------------------------------------------ agent pipeline
STEPS = [  # key, label, icon
    ("guard", "Security", "🛡️"),
    ("log", "Log intel", "📜"),
    ("rca", "Root cause", "🎯"),
    ("kb", "Knowledge", "📚"),
    ("fix", "Remediation", "🛠️"),
    ("book", "Runbook", "✅"),
    ("drafts", "Jira ‖ Slack", "🎫"),
    ("approval", "Approval", "✋"),
]
AGENT_TO_STEP = {
    "Security Guard": "guard", "Log Intelligence Agent": "log", "Root Cause Agent": "rca",
    "Knowledge Agent": "kb", "Remediation Agent": "fix", "Cookbook Agent": "book",
    "Jira Agent": "drafts", "Notification Agent": "drafts", "Human Approval Gate": "approval",
}
MODE_LABEL = {"llm": "AI", "llm (cached)": "AI · cached", "heuristic": "rule-based", "deterministic": "rule-based",
              "rag": "RAG", "human-in-the-loop": "human"}


def mode_label(mode: str | None) -> str:
    return MODE_LABEL.get(mode or "", mode or "-")


class Pipeline:
    """Tracks each agent's state; rendered as a row of chips (live during the run and afterwards)."""

    def __init__(self) -> None:
        self.state = {k: "pending" for k, _, _ in STEPS}
        self.meta: dict[str, str] = {}
        self.feed: list[str] = []
        self._drafts: set[str] = set()

    def apply(self, entry: dict) -> None:
        step = AGENT_TO_STEP.get(entry.get("agent", ""))
        if not step:
            return
        self.feed.append(f"{entry['agent']}: {entry.get('detail', '')}")
        if step == "drafts":
            if self.state["drafts"] == "done":  # ticket creation after approval: don't overwrite the draft chip
                return
            self._drafts.add(entry["agent"])
            if len(self._drafts) < 2:
                return
            self.state["drafts"], self.meta["drafts"] = "done", "parallel drafts"
            return
        if step == "approval":
            approved = not entry.get("detail", "").endswith("none")
            self.state["approval"] = "done" if approved else "declined"
            self.meta["approval"] = "approved" if approved else "declined"
            return
        self.state[step] = "done"
        self.meta[step] = f"{mode_label(entry.get('mode'))} · {entry.get('duration_s', 0)}s"

    def waiting_for_human(self) -> None:
        self.state["approval"], self.meta["approval"] = "waiting", "waiting for you"

    def skip_rest(self) -> None:
        for k in self.state:
            if self.state[k] == "pending":
                self.state[k], self.meta[k] = "skipped", "not needed"

    def chips_html(self, running: bool) -> str:
        active = next((k for k, _, _ in STEPS if self.state[k] == "pending"), None) if running else None
        out = []
        for key, label, icon in STEPS:
            st = "running" if key == active else self.state[key]
            glyph = {"done": "✓", "waiting": "⏸", "skipped": "–", "declined": "✕", "pending": "○"}.get(st, "")
            g = '<span class="op-spin"></span>' if st == "running" else f'<span class="g">{glyph}</span>'
            meta = "working…" if st == "running" else self.meta.get(key, "queued")
            out.append(f'<div class="op-chip {st}"><div class="t">{g}{icon} {escape(label)}</div>'
                       f'<div class="m">{escape(meta)}</div></div>')
        return '<div class="op-pipe">' + "".join(out) + "</div>"

    def feed_html(self, n: int = 3) -> str:
        return '<div class="op-feed">' + "".join(f"<div>› {escape(x[:180])}</div>" for x in self.feed[-n:]) + "</div>"


def pipeline_head(title: str, right: str) -> str:
    return f'<div class="op-pipehead"><b>{escape(title)}</b><span>{escape(right)}</span></div>'


def pipeline_from_state(state: dict, waiting: bool) -> Pipeline:
    p = Pipeline()
    for entry in state.get("trace", []):
        p.apply(entry)
    if not (state.get("triage") or {}).get("is_incident", True):
        p.skip_rest()
    elif waiting:
        p.waiting_for_human()
    return p


# ------------------------------------------------------------------ small pieces
def pill(text: str, color: str = "#4F8BF9", href: str | None = None) -> str:
    body = escape(text)
    if href:
        body = f'<a href="{escape(href)}" target="_blank" rel="noopener">{body} ↗</a>'
    return f'<span class="op-pill" style="background:{color}1F;color:{color};border-color:{color}55">{body}</span>'


def status_grid(items: list[tuple[str, str, str]]) -> str:
    """items: (name, detail, colour)"""
    cells = "".join(f'<div class="op-s"><i style="background:{c}"></i><div>{escape(n)}<small>{escape(d)}</small></div></div>'
                    for n, d, c in items)
    return f'<div class="op-status">{cells}</div>'


def clip(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ------------------------------------------------------------------ incident brief
def _stats_html(state: dict, elapsed: float | None, cost: float) -> str:
    s = state["summary"]
    lc = s["level_counts"]
    items = [
        (f"{s['total_lines']:,}", "log events"),
        (f"{lc['CRITICAL'] + lc['ERROR']:,}", "errors"),
        (f"{lc['WARN']:,}", "warnings"),
        (f"{len(s.get('services') or {})}", "services"),
        (f"{s.get('unique_signatures', 0)}", "error patterns"),
    ]
    if elapsed is not None:
        items.append((f"{elapsed:.1f}s", "analysis time"))
    items.append((f"${cost:.4f}", "AI cost"))
    return '<div class="op-stats">' + "".join(f"<div><b>{v}</b>{escape(label)}</div>" for v, label in items) + "</div>"


def actions_html(state: dict) -> str:
    """Outcome of the approval decision, shown at the bottom of the brief."""
    approval = state.get("approval")
    if not approval:
        return ""
    pills = []
    jr, sr = state.get("jira_result") or {}, state.get("slack_result") or {}
    if jr.get("status") == "created":
        pills.append(pill(f"🎫 Jira {jr.get('key')}", "#34D399", jr.get("url")))
    elif jr:
        pills.append(pill(f"🎫 Jira {jr.get('status')}", "#FBBF24" if jr.get("status") == "skipped" else "#F87171"))
    if sr.get("status") == "sent":
        pills.append(pill("💬 Slack alert sent", "#34D399"))
    elif sr:
        pills.append(pill(f"💬 Slack {sr.get('status')}", "#FBBF24" if sr.get("status") == "skipped" else "#F87171"))
    if not (approval.get("jira") or approval.get("slack")):
        pills.append(pill("External actions declined", "#94A3B8"))
    who = escape(f"{approval.get('by', '')} · {approval.get('at', '')}".strip(" ·"))
    return f'<div style="margin-top:12px"><span class="op-label">Actions</span><div style="margin-top:6px">{"".join(pills)}' \
           f'<span class="op-muted" style="font-size:.75rem">{who}</span></div></div>'


def brief_html(state: dict, elapsed: float | None, cost: float, rca_mode: str) -> str:
    t = state["triage"]
    if not t.get("is_incident"):
        return (f'<div class="op-brief op-fade" style="--sev:#34D399">{pill("Healthy", "#34D399")}'
                f'<div class="op-title">No incident detected</div><div class="op-rc">{escape(t.get("summary", ""))}</div>'
                f'{_stats_html(state, elapsed, cost)}</div>')

    rc = state.get("root_cause") or {}
    sev = t.get("severity", "P3")
    color = SEVERITY.get(sev, "#4F8BF9")
    services = "".join(pill(x, "#94A3B8") for x in (t.get("affected_services") or [])[:5])
    conf = float(rc.get("confidence") or 0)
    conf_color = "#34D399" if conf >= 0.7 else "#FBBF24" if conf >= 0.5 else "#F87171"

    order = {"immediate": 0, "short-term": 1, "long-term": 2}
    recs = sorted((state.get("remediation") or {}).get("recommendations", []), key=lambda r: order.get(r.get("priority"), 3))
    tiles = [("Probable root cause", rc.get("category_label", "-"))]
    if recs:
        tiles.append(("Do now", recs[0]["title"]))
    if len(recs) > 1:
        tiles.append(("Then", recs[1]["title"]))
    if t.get("business_impact"):
        tiles.append(("Business impact", clip(t["business_impact"], 110)))
    tiles_html = "".join(f'<div class="op-tile"><div class="op-label">{escape(label)}</div><div class="v">{escape(v)}</div></div>'
                         for label, v in tiles)
    review = (f'<div style="margin-top:8px">{pill("Needs human review", "#FBBF24")}</div>'
              if rc.get("needs_human_review") else "")

    html = f"""
<div class="op-brief op-fade" style="--sev:{color}">
  <div class="op-row">
    <div style="flex:1;min-width:260px">
      {pill(sev, color)}{services}
      <div class="op-title">{escape(t.get('incident_title', 'Incident'))}</div>
      <div class="op-rc">{escape(clip(rc.get('root_cause') or t.get('summary', ''), 320))}</div>
      {review}
    </div>
    <div class="op-conf">
      <div class="op-label">Confidence</div>
      <div class="v" style="color:{conf_color}">{conf:.0%}</div>
      <div class="op-bar"><i style="width:{conf * 100:.0f}%;background:{conf_color}"></i></div>
      <div class="s" style="margin-top:4px">{escape(rca_mode)} · {len(rc.get('evidence') or [])} lines verified</div>
    </div>
  </div>
  <div class="op-grid">{tiles_html}</div>
  {_stats_html(state, elapsed, cost)}
  {actions_html(state)}
</div>"""
    # Markdown treats indented lines as code blocks, so flatten the HTML onto one line.
    return re.sub(r"\n\s*", "", html)


# ------------------------------------------------------------------ slack preview
_SLACK_EMOJI = {":red_circle:": "🔴", ":large_orange_circle:": "🟠", ":large_yellow_circle:": "🟡", ":white_circle:": "⚪",
                ":ticket:": "🎫", ":white_check_mark:": "✅", ":hourglass_flowing_sand:": "⏳"}
_LINK = re.compile(r"<(https?://[^|>\s\"]+)\|([^>]+)>")


def _emoji(text: str) -> str:
    for code, char in _SLACK_EMOJI.items():
        text = text.replace(code, char)
    return text


def _mrkdwn(text: str) -> str:
    """Slack mrkdwn -> HTML. Untrusted parts were already escaped (&amp; &lt; &gt;) by the
    Notification Agent, so the only raw '<' left are the agent's own <url|label> links."""
    out = []
    for i, part in enumerate(_emoji(text).split("```")):
        if i % 2:  # inside a code block
            code = part.strip().replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
            out.append(f'<div class="pre">{code}</div>')
            continue
        links: list[str] = []

        def keep(m: re.Match, links: list[str] = links) -> str:  # swap trusted links for placeholders
            label = m.group(2).replace("<", "&lt;").replace(">", "&gt;")
            links.append(f'<a href="{m.group(1)}" target="_blank" rel="noopener">{label}</a>')
            return f"\x00{len(links) - 1}\x00"

        part = _LINK.sub(keep, part).replace("<", "&lt;")  # everything that isn't a trusted link is escaped
        part = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", part)
        part = re.sub(r"\x00(\d+)\x00", lambda m, links=links: links[int(m.group(1))], part)
        lines = [f'<div class="q">{ln[1:]}</div>' if ln.startswith(">") else ln for ln in part.split("\n")]
        out.append("<br>".join(lines).replace("</div><br>", "</div>"))
    return "".join(out)


def _slack_blocks(blocks: list[dict]) -> str:
    html = []
    for b in blocks:
        kind = b.get("type")
        if kind == "header":
            html.append(f'<div class="h">{_emoji(escape(b["text"]["text"]))}</div>')
        elif kind == "context":
            html.append('<div class="c">' + " ".join(_mrkdwn(e.get("text", "")) for e in b.get("elements", [])) + "</div>")
        elif kind == "divider":
            html.append('<div class="d"></div>')
        elif kind == "section" and "fields" in b:
            html.append('<div class="f">' + "".join(f"<div>{_mrkdwn(f['text'])}</div>" for f in b["fields"]) + "</div>")
        elif kind == "section" and "text" in b:
            html.append(f'<div class="s">{_mrkdwn(b["text"]["text"])}</div>')
    return "".join(html)


def slack_html(payload: dict) -> str:
    """Renders the Block Kit payload the way Slack shows it (approximately), for the preview."""
    body = _slack_blocks(payload.get("blocks", []))
    for att in payload.get("attachments", []):
        color = att.get("color", "#9AA4B2")
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            color = "#9AA4B2"
        body += f'<div class="att" style="border-left-color:{color}">{_slack_blocks(att.get("blocks", []))}</div>'
    return ('<div class="op-slack"><div class="av">🛰️</div><div class="bd"><div class="who"><b>OpsPilot AI</b>'
            '<span class="app">APP</span><span class="tm">now</span></div>' + body + "</div></div>")


# ------------------------------------------------------------------ evidence
_LEVEL_RE = re.compile(r"\b(CRITICAL|FATAL|ERROR|WARN(?:ING)?)\b", re.I)


def evidence_html(evidence: list[dict], change_lines: set[int]) -> str:
    rows = []
    # chronological (file order) so the evidence reads as a story: change -> warnings -> errors
    for ev in sorted(evidence, key=lambda e: e.get("line") if isinstance(e.get("line"), int) else 10**9):
        log = str(ev.get("log", ""))
        m = _LEVEL_RE.search(log)
        lvl = (m.group(1).upper() if m else "")
        cls = "err" if lvl in ("CRITICAL", "FATAL", "ERROR") else "warn" if lvl.startswith("WARN") else ""
        if ev.get("line") in change_lines:
            cls += " chg"
        tag = pill("change", "#A78BFA") if ev.get("line") in change_lines else ""
        rows.append(f'<div class="op-line {cls}"><div class="n">L{escape(str(ev.get("line", "?")))}</div>'
                    f'<div class="b"><code>{escape(clip(log, 400))}</code>'
                    f'<div class="why">{tag}{escape(ev.get("explanation", ""))}</div></div></div>')
    return '<div class="op-log op-fade">' + "".join(rows) + "</div>"
