"""Global stylesheet. One place for colours, spacing and motion so every screen looks consistent."""

SEVERITY = {"P1": "#F87171", "P2": "#FB923C", "P3": "#FACC15", "P4": "#94A3B8"}
SEVERITY_DOT = {"P1": "🔴", "P2": "🟠", "P3": "🟡", "P4": "⚪"}
LEVEL_COLORS = {"CRITICAL": "#DC2626", "ERROR": "#F87171", "WARN": "#FBBF24", "INFO": "#475569"}
ACCENT = "#4F8BF9"
VIOLET = "#A78BFA"
OK = "#34D399"

CSS = """
<style>
:root {
  --op-accent: #4F8BF9; --op-border: rgba(148,163,184,.18); --op-card: rgba(148,163,184,.05);
  --op-tile: rgba(148,163,184,.08); --op-muted: #94A3B8; --op-soft: #CBD5E1;
  --op-ok: #34D399; --op-warn: #FBBF24; --op-err: #F87171; --op-violet: #A78BFA;
}
/* the top navigation header is 60px tall and overlays the page, so start content below it */
.block-container, [data-testid="stMainBlockContainer"] { padding-top: 4.6rem !important; padding-bottom: 4rem; max-width: 1280px; }

/* Smoothness: keep content fully visible while Streamlit reruns (no grey-out flicker) */
[data-stale="true"], .stale-element, [data-testid="stElementContainer"][data-stale="true"] {
  opacity: 1 !important; transition: none !important; }
@keyframes opfade { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@keyframes oppulse { 0%,100% { box-shadow: 0 0 0 0 rgba(79,139,249,.45); } 50% { box-shadow: 0 0 0 6px rgba(79,139,249,0); } }
@keyframes opspin { to { transform: rotate(360deg); } }
.op-fade { animation: opfade .35s ease-out; }

.op-muted { color: var(--op-muted); }
.op-hero h1 { font-size: 2.1rem; margin: 0; padding: 0; line-height: 1.2; }
.op-hero p { color: var(--op-muted); margin: .35rem 0 0; font-size: 1.02rem; }
.op-steps { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; margin: 1.1rem 0 1.4rem; }
.op-step { border: 1px solid var(--op-border); background: var(--op-card); border-radius: 12px; padding: 12px 14px; }
.op-step b { display: block; font-size: .92rem; margin-bottom: 2px; }
.op-step span:not(.op-num) { color: var(--op-muted); font-size: .82rem; line-height: 1.45; display: block; }
.op-num { display: inline-flex; width: 22px; height: 22px; border-radius: 50%; align-items: center; justify-content: center;
  background: rgba(79,139,249,.16); color: var(--op-accent); font-size: .75rem; font-weight: 700; margin-bottom: 6px; }
.op-section { font-size: .78rem; letter-spacing: .06em; text-transform: uppercase; color: var(--op-muted);
  font-weight: 600; margin: .4rem 0 .5rem; }

.op-pill { display: inline-flex; align-items: center; gap: 5px; padding: 2px 10px; border-radius: 999px; font-size: .74rem;
  font-weight: 600; border: 1px solid; margin: 0 6px 4px 0; white-space: nowrap; }
.op-pill a { color: inherit; text-decoration: none; }

/* agent pipeline */
.op-pipehead { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px; gap: 8px; flex-wrap: wrap; }
.op-pipehead b { font-size: .95rem; }
.op-pipehead span { color: var(--op-muted); font-size: .82rem; font-variant-numeric: tabular-nums; }
.op-pipe { display: flex; flex-wrap: wrap; gap: 8px; }
.op-chip { flex: 1 1 96px; min-width: 92px; border: 1px solid var(--op-border); border-radius: 10px; padding: 8px 10px;
  background: var(--op-card); transition: background .3s, border-color .3s, opacity .3s; }
.op-chip .t { font-size: .8rem; font-weight: 600; display: flex; gap: 6px; align-items: center; white-space: nowrap; }
.op-chip .m { font-size: .7rem; color: var(--op-muted); margin-top: 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.op-chip.pending .t { color: var(--op-muted); }
.op-chip.done { border-color: rgba(52,211,153,.45); background: rgba(52,211,153,.08); }
.op-chip.done .g { color: var(--op-ok); }
.op-chip.running { border-color: var(--op-accent); background: rgba(79,139,249,.10); animation: oppulse 1.4s ease-in-out infinite; }
.op-chip.waiting { border-color: rgba(251,191,36,.6); background: rgba(251,191,36,.10); }
.op-chip.waiting .g { color: var(--op-warn); }
.op-chip.skipped, .op-chip.declined { opacity: .45; }
.op-spin { width: 10px; height: 10px; border: 2px solid rgba(79,139,249,.3); border-top-color: var(--op-accent);
  border-radius: 50%; animation: opspin .8s linear infinite; display: inline-block; }
.op-feed { margin-top: 10px; font-size: .78rem; color: var(--op-muted); font-family: ui-monospace, Consolas, monospace; }
.op-feed div { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

/* incident brief */
.op-brief { border: 1px solid var(--op-border); border-radius: 14px; padding: 18px 20px; background: var(--op-card);
  box-shadow: inset 0 3px 0 var(--sev, #4F8BF9); margin: 14px 0 10px; }
.op-row { display: flex; justify-content: space-between; gap: 18px; flex-wrap: wrap; }
.op-title { font-size: 1.38rem; font-weight: 650; margin: .45rem 0 .25rem; line-height: 1.3; }
.op-label { font-size: .72rem; color: var(--op-muted); text-transform: uppercase; letter-spacing: .05em; }
.op-rc { color: var(--op-soft); font-size: .95rem; line-height: 1.55; max-width: 860px; }
.op-conf { text-align: right; min-width: 120px; }
.op-conf .v { font-size: 2.1rem; font-weight: 700; line-height: 1.1; font-variant-numeric: tabular-nums; }
.op-conf .s { font-size: .75rem; color: var(--op-muted); }
.op-bar { height: 6px; border-radius: 99px; background: var(--op-tile); margin-top: 6px; overflow: hidden; }
.op-bar i { display: block; height: 100%; border-radius: 99px; }
.op-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; margin-top: 14px; }
.op-tile { background: var(--op-tile); border-radius: 10px; padding: 10px 12px; }
.op-tile .v { font-size: .9rem; margin-top: 3px; line-height: 1.4; }
.op-stats { display: flex; flex-wrap: wrap; gap: 6px 22px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--op-border); }
.op-stats div { font-size: .8rem; color: var(--op-muted); }
.op-stats b { color: var(--op-soft); font-size: .92rem; font-variant-numeric: tabular-nums; margin-right: 4px; }

/* evidence log lines */
.op-log { border: 1px solid var(--op-border); border-radius: 10px; overflow: hidden; margin: 4px 0 12px; }
.op-line { display: grid; grid-template-columns: 62px minmax(0, 1fr); border-bottom: 1px solid var(--op-border); }
.op-line:last-child { border-bottom: 0; }
.op-line .n { color: var(--op-muted); font: 12px ui-monospace, Consolas, monospace; padding: 9px 10px; background: var(--op-tile); text-align: right; }
.op-line .b { padding: 8px 12px; min-width: 0; }
.op-line code { white-space: pre-wrap; word-break: break-word; font-size: 12px; background: none; color: var(--op-soft); padding: 0; }
.op-line.err code { color: #FCA5A5; } .op-line.warn code { color: #FCD34D; }
.op-line.chg { box-shadow: inset 3px 0 0 var(--op-violet); }
.op-line .why { font-size: .8rem; color: var(--op-muted); margin-top: 4px; }

/* sidebar status */
.op-brand { font-size: 1.25rem; font-weight: 700; margin: 0; }
.op-brand-sub { color: var(--op-muted); font-size: .8rem; margin: 0 0 .6rem; }
.op-status { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: .6rem; }
.op-s { font-size: .76rem; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--op-border); display: flex; gap: 7px; align-items: center; }
.op-s i { width: 7px; height: 7px; border-radius: 50%; flex: none; }
.op-s small { color: var(--op-muted); display: block; font-size: .74rem; line-height: 1.3; }

.op-session { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: .8rem; }
.op-session div { border: 1px solid var(--op-border); border-radius: 8px; padding: 7px 9px; font-size: .7rem; color: var(--op-muted); }
.op-session b { display: block; font-size: 1.05rem; color: var(--op-soft); font-variant-numeric: tabular-nums; }
.st-key-samples [data-testid="stHorizontalBlock"] { flex-wrap: wrap; row-gap: 12px; }
.st-key-samples [data-testid="stColumn"] { flex: 1 1 180px !important; min-width: 180px; max-width: 100%; width: auto !important; }
[class*="st-key-wrap-"] [data-testid="stHorizontalBlock"] { flex-wrap: wrap; row-gap: 16px; }
[class*="st-key-wrap-"] [data-testid="stColumn"] { flex: 1 1 440px !important; min-width: min(440px, 100%); width: auto !important; }
.op-quota { font-size: .74rem; color: var(--op-muted); border: 1px solid var(--op-border); border-radius: 8px;
  padding: 7px 9px; margin: -4px 0 .8rem; line-height: 1.4; }
.op-quota b { color: var(--op-soft); }
.op-quota.warn { border-color: rgba(251,191,36,.5); background: rgba(251,191,36,.08); }
.op-ready { display: inline-block; font-size: .85rem; color: var(--op-ok); background: rgba(52,211,153,.08);
  border: 1px solid rgba(52,211,153,.35); border-radius: 999px; padding: 4px 14px; margin: -.4rem 0 1rem; }
.op-quota.ok { border-color: rgba(52,211,153,.4); background: rgba(52,211,153,.07); }
.op-quota.ok b:first-child { color: var(--op-ok); }
.op-card-t { font-weight: 650; font-size: .95rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.op-card-s { color: var(--op-muted); font-size: .8rem; line-height: 1.35; min-height: 2.7em; margin: 3px 0 2px; }

/* slack message preview */
.op-slack { display: flex; gap: 10px; background: #1A1D21; border: 1px solid #2C2D30; border-radius: 10px; padding: 14px 16px;
  color: #D1D2D3; font-size: .88rem; line-height: 1.5; }
.op-slack .av { width: 36px; height: 36px; border-radius: 8px; background: #1F2A44; display: flex; align-items: center;
  justify-content: center; font-size: 1.2rem; flex: none; }
.op-slack .bd { min-width: 0; flex: 1; }
.op-slack .who { margin-bottom: 4px; } .op-slack .who b { color: #F8F8F8; }
.op-slack .app { font-size: .62rem; background: #2C2D30; color: #ABABAD; padding: 1px 4px; border-radius: 3px; margin: 0 6px; }
.op-slack .tm { font-size: .72rem; color: #ABABAD; }
.op-slack .h { font-size: 1.05rem; font-weight: 800; color: #F8F8F8; margin: 2px 0 4px; }
.op-slack .c { font-size: .76rem; color: #ABABAD; margin: 4px 0; }
.op-slack .s { margin: 6px 0; }
.op-slack .f { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 16px; margin: 4px 0 8px; }
.op-slack .q { border-left: 4px solid #4A4B4E; padding-left: 10px; margin: 2px 0; }
.op-slack .d { border-top: 1px solid #2C2D30; margin: 8px 0; }
.op-slack .att { border-left: 4px solid; border-radius: 0; padding: 2px 0 2px 12px; margin-top: 8px; }
.op-slack .pre { background: #222529; border: 1px solid #35373B; border-radius: 4px; padding: 6px 8px; font-size: .74rem;
  font-family: ui-monospace, Consolas, monospace; word-break: break-word; margin: 4px 0; color: #E8912D; }
.op-slack a { color: #1D9BD1; text-decoration: none; }

@media (max-width: 640px) {
  .op-conf { text-align: left; }
  .op-title { font-size: 1.2rem; }
  .op-hero h1 { font-size: 1.6rem; }
}

div[data-testid="stMetric"] { background: var(--op-card); border: 1px solid var(--op-border); border-radius: 12px; padding: 10px 14px; }
.stTabs [data-baseweb="tab-list"] { gap: 6px; }
.stTabs [data-baseweb="tab"] { padding-left: 4px; padding-right: 4px; }
</style>
"""
