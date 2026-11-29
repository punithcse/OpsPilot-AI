# 🛰️ OpsPilot AI — Multi-Agent DevOps Incident Analysis Suite

[![tests](https://github.com/punithcse/OpsPilot-AI/actions/workflows/tests.yml/badge.svg)](https://github.com/punithcse/OpsPilot-AI/actions/workflows/tests.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)
![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-purple)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-red)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> From raw application logs to root cause, evidence-backed fixes, a runbook checklist, a Jira ticket and a Slack alert — produced by collaborating AI agents, with a human approving every external action.

**Live demo:** https://opspilot-incidents.streamlit.app<br>
**Demo video:** [Watch on Loom](https://www.loom.com/share/f9d1ff4c01984af492b23d262834000b)<br>
**Repo:** https://github.com/punithcse/OpsPilot-AI

> **▶ Try it in 30 seconds, with no sign-up or API key:** open the [live demo](https://opspilot-incidents.streamlit.app) and click **Analyze** on **Checkout outage**. AI is included.

![OpsPilot AI incident brief: live agent pipeline, root cause with confidence, next actions and the approval bar](docs/images/incident-brief.png)

## Results at a glance
| Metric | Result |
|---|---|
| **Root-cause accuracy** | **100%** on 10 labelled incident scenarios (AI mode, Claude Haiku 5.5) |
| **Severity accuracy / evidence verified** | **100% / 100%**: every cited log line is checked against the real file |
| **Cost per incident** | **about $0.003** for a new log; **$0** for repeats (cache) |
| **Time per incident** | **about 35–45 s** for a new log with AI; **about 2 s** for the bundled samples |
| **Quality gates** | 33 automated tests + the eval suite on every push (GitHub Actions) |
| **Works without AI** | every agent has a rule-based fallback (also 100% on the eval suite) |

---

## The problem
When production breaks, on-call engineers dig through thousands of log lines, separate the root cause from the noise, search runbooks, write a ticket and notify the team — by hand, under pressure. That is slow and depends on who happens to be on call.

## The solution
OpsPilot AI takes an uploaded log file and runs it through a **LangGraph** workflow of specialised agents:

| # | Agent | What it does | Model |
|---|---|---|---|
| 🛡️ | **Security Guard** | Redacts secrets, tokens, passwords, emails, IPs and card numbers *before* anything reaches an AI | none (deterministic) |
| 1 | **Log Intelligence Agent** | Parses plain / key=value / JSON logs, classifies events, groups similar errors, triages severity (P1–P4) | fast |
| 2 | **Root Cause Agent** | Uses chronology to separate root cause from symptoms, cites log lines as evidence; a guardrail removes citations that don't exist | reasoning |
| 3 | **Knowledge Agent** | RAG over SRE runbooks (LlamaIndex + LanceDB + local embeddings) and memory of similar past incidents | none (retrieval) |
| 4 | **Remediation Agent** | Prioritised fixes (immediate / short-term / long-term) with risk, rationale, suggested commands and runbook citations | reasoning |
| 5 | **Cookbook Agent** | Phase-by-phase checklist (Triage → Mitigate → Fix → Verify → Prevent), downloadable as Markdown | fast |
| 6 | **Jira Agent** | Drafts a full incident ticket; creates it via Jira REST API **after approval** | none |
| 7 | **Notification Agent** | Drafts a Slack Block Kit alert; sends it via webhook **after approval**, including the Jira link | none |
| ✋ | **Human Approval Gate** | LangGraph `interrupt` — the workflow pauses until a person approves or declines | — |

### Workflow
```mermaid
flowchart TD
    U(["Log upload"]) --> G["Security Guard<br/>redacts secrets"]
    G --> L["1 · Log Intelligence<br/>parse and triage"]
    L -->|incident| R["2 · Root Cause<br/>evidence + guardrail"]
    L -.->|healthy| F(["Finalize<br/>history + cost"])
    R --> K["3 · Knowledge<br/>runbook search"]
    K --> M["4 · Remediation<br/>prioritised fixes"]
    M --> C["5 · Cookbook<br/>checklist"]
    C --> J["6 · Jira Agent<br/>ticket draft"]
    C --> N["7 · Notification<br/>Slack draft"]
    J --> H{{"Human approval"}}
    N --> H
    H -->|approved| D["Dispatch<br/>Jira + Slack"]
    H -.->|declined| F
    D --> F
```
The Jira and Notification agents run **in parallel**. Nothing leaves the system until a person approves it.

#### Evidence: every claim points at real log lines
The release (purple marker) lands just before the first error (red marker). The cited lines are verified against the uploaded file.

![Timeline with the deploy marker just before the first error, the cited evidence lines and the agent's reasoning](docs/images/evidence.png)

#### The Slack alert, sent only after a person approves it
<p align="center">
  <img src="docs/images/slack-alert.png" width="460" alt="Slack alert with severity, root cause, key evidence and immediate actions"/>
</p>

### Why multi-agent, not one big prompt?
- **Each step gets the right tool.** Parsing, grouping, redaction and retrieval are deterministic code; only the judgement calls (triage, root cause, fixes, checklist) use an LLM. That makes it cheaper, faster and reproducible.
- **Each agent is checkable.** The Root Cause agent's evidence is verified against real log lines, the Knowledge agent's sources are cited, and every agent has its own trace, cost and fallback.
- **Right model per task.** Triage and checklists use a "fast" model slot and root cause and fixes use a "reasoning" slot, each configurable. Both default to the budget model (Claude Haiku 5.5); switch the reasoning slot to Claude Sonnet 5.5 for deeper analysis.
- **Control points.** The workflow can branch (a healthy log stops early), run steps in parallel, and pause for a human. That's natural in a graph and awkward inside one prompt.

## What makes it production-minded
- **Security:** redaction before AI, prompt-injection defence (logs are treated as untrusted data — see the `auth_failure_with_injection.log` sample), human approval for external actions, no automatic infrastructure changes.
- **Cost optimisation:** deterministic parsing and grouping mean the LLM sees a compact summary, not 5,000 raw lines. Models are routed per task (fast vs reasoning slot, both Claude Haiku 5.5 by default), and identical prompts come from a SQLite cache at $0. Tokens and $ are shown for every agent.
- **Reliability:** every LLM agent has a deterministic fallback, so the product still works with no API key or during a provider outage. Structured output uses tool calling (the provider returns well-formed JSON), validated with Pydantic, with one retry. Tokens spent on a failed call are still reported.
- **Measured cost:** the full 10-scenario eval suite costs about $0.03 on Claude Haiku 5.5 with 100% root-cause accuracy; re-runs are nearly free thanks to the cache.
- **Observability:** LangSmith tracing of every graph run (each agent, prompt, response, tokens and latency) plus the in-app **Under the hood** tab (mode, model, tokens, cost and time per agent).
- **Built for the on-call engineer:** one-click sample incidents, a live agent pipeline while the graph runs, an incident brief that puts the root cause, confidence, next action and approval on one card, a timeline marking the deploy before the first error, and a one-click postmortem export. Partial reruns (`st.fragment`), cached data and background loading of the knowledge base keep it fast: repeat page loads take about a second.
- **Evals:** `evals/` scores root-cause accuracy, severity accuracy and evidence verification against labelled scenarios.
- **Continuous integration:** GitHub Actions runs the test suite, the eval suite (every scenario must pass) and the setup checker on every push, with no secrets and at no cost.
- **Instant samples:** the real AI answers for the 10 sample incidents ship with the app (`data/llm_seed_cache.json`, rebuilt with `scripts/build_seed_cache.py`), so sample analyses are instant and free even on a fresh deployment. They're labelled **AI · cached** in the app.
- **Safe to share publicly:** an optional per-visitor limit on fresh AI analyses and a daily AI budget protect the host's OpenRouter key (cached answers stay free and unlimited). Visitors can paste their own OpenRouter key for unlimited use; it stays in server memory for their session only and never reaches logs, history or traces.

## Tech stack
Python · Streamlit · LangGraph · LangChain · OpenRouter · LlamaIndex · LanceDB · FastEmbed · LangSmith · SQLite · Jira Cloud REST API · Slack webhooks

## Run locally (Windows PowerShell)
```powershell
git clone https://github.com/punithcse/OpsPilot-AI.git
cd OpsPilot-AI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env      # then add your keys (all optional)
.\.venv\Scripts\python.exe scripts\check_setup.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```
macOS/Linux: use `.venv/bin/python` and `cp` instead.

Without any keys the app runs in **rule-based mode** (deterministic fallbacks for every agent), which is fully functional for demos. Add `OPENROUTER_API_KEY` to turn on the LLM agents. **Step-by-step instructions for OpenRouter, Slack, Jira and LangSmith: [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md).**

### Useful commands
```powershell
.\.venv\Scripts\python.exe -m pytest -q                    # unit + end-to-end workflow tests (offline)
.\.venv\Scripts\python.exe -m evals.run_evals              # evaluation suite (add --strict to fail on any miss)
.\.venv\Scripts\python.exe scripts\check_setup.py          # check keys and integrations
.\.venv\Scripts\python.exe -m rag.ingestion                # rebuild the runbook vector index
.\.venv\Scripts\python.exe scripts\generate_sample_logs.py # regenerate demo logs
```

## Sample incidents (`data/sample_logs/`)
| File | Scenario | Expected root cause |
|---|---|---|
| `db_pool_exhaustion.log` | Checkout outage after release v2.14.0 | database (connection pool) |
| `k8s_oom_crashloop.log` | Recommendations down, JSON logs | memory (OOMKilled) |
| `tls_cert_expiry.log` | Payments failing | expired partner TLS certificate |
| `disk_full.log` | Orders failing, key=value logs | disk full |
| `api_rate_limit.log` | Campaign emails failing | third-party rate limit (429) |
| `auth_failure_with_injection.log` | 401s + a prompt-injection attempt in the log | auth |
| `bad_deploy_null_pointer.log` | Cart errors after release v3.8.0 | application bug |
| `redis_cache_outage.log` | Logins and carts failing | Redis cache outage |
| `slow_query_missing_index.log` | Order history timing out after a migration | database (missing index) |
| `healthy_service.log` | Normal traffic | no incident |

## Adding scenarios and runbooks
- **New incident log:** add a scenario function to `scripts/generate_sample_logs.py` (or drop a real, anonymised `.log` file into `data/sample_logs/`), then add a line to `evals/dataset.json` with `expected_category`, `expected_severity` and `must_mention`. Valid categories: `database, memory, disk, tls_certificate, cache, rate_limit, auth, kubernetes, network, performance, application, deployment, other`.
- **New runbook:** add a Markdown file to `data/runbooks/` with a `# Title` and `## Symptoms / ## Immediate mitigation / ## Prevention` sections. The vector index rebuilds automatically on the next start.
- Run `pytest -q` and the eval suite before committing.

## Configuration
| Variable | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | Enables the LLM agents |
| `OPSPILOT_FAST_MODEL` / `OPSPILOT_REASONING_MODEL` | Model routing. Budget default: Claude Haiku 5.5 for both (about $0.003 per incident). Set the reasoning model to Claude Sonnet 5.5 (about $0.05 per incident) for deeper analysis |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | LangSmith tracing |
| `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `JIRA_PROJECT_KEY`, `JIRA_ISSUE_TYPE` | Jira ticket creation |
| `SLACK_WEBHOOK_URL` | Slack alerts |
| `OPSPILOT_AI_LIMIT_PER_HOUR` | Optional. Fresh (uncached) AI analyses each visitor may run per hour on your key; after that, new logs use rule-based analysis. Empty or 0 = unlimited (use for local) |
| `OPSPILOT_DAILY_BUDGET_USD` | Optional. Total AI spend per day on your key across all visitors (for example `1.00`). Empty or 0 = unlimited |

## Deploy (Streamlit Community Cloud)
1. Push this repo to GitHub.
2. On share.streamlit.io choose **New app**, pick the repo, branch `main`, main file `app.py`, and under **Advanced settings** Python 3.13 (the tested version).
3. Under **Advanced settings → Secrets** paste your keys in TOML form:
   ```toml
   OPENROUTER_API_KEY = "sk-or-..."
   OPSPILOT_FAST_MODEL = "anthropic/claude-haiku-5.5"
   OPSPILOT_REASONING_MODEL = "anthropic/claude-haiku-5.5"
   # protect your key on a public URL
   OPSPILOT_AI_LIMIT_PER_HOUR = "5"
   OPSPILOT_DAILY_BUDGET_USD = "1.00"
   # optional: LangSmith tracing for the public app
   # LANGSMITH_TRACING = "true"
   # LANGSMITH_API_KEY = "lsv2_..."
   # LANGSMITH_PROJECT = "opspilot-ai"
   ```
   A public URL can be used by anyone, so leave the Jira and Slack keys out: visitors still see the full ticket and Slack previews, and **Approve and send** reports them as skipped instead of posting to your workspace. Show the real Jira and Slack flow from your local app (and in the demo video). The two limit settings keep your OpenRouter key safe: each visitor gets a few fresh AI analyses per hour, and anyone can paste their own key in the sidebar (**Use your own OpenRouter key**) for unlimited use. If you also turn on LangSmith for the public app, visitors' redacted logs and prompts appear in your LangSmith project.
4. Deploy. On first start the app downloads the small embedding model and builds the runbook index in the background (under a minute) while the page is already usable; later visits load in about a second. Incident history on Streamlit Cloud is temporary and resets when the app restarts.
5. **After pushing code changes, reboot the app** (**Manage app → ⋮ → Reboot app**). Streamlit's file watcher is turned off in `.streamlit/config.toml` because it slowed every page load by several seconds, so a running app doesn't pick up new code on its own.

## Project structure
```text
OpsPilot-AI/
├── app.py                      # Streamlit dashboard: pages, live agent pipeline, approval flow
├── config.py                   # settings from .env / Streamlit secrets, model pricing
├── requirements.txt
├── .env.example                # template for your keys (copy to .env)
│
├── agents/                     # the seven agents
│   ├── log_agent.py            #   1. Log Intelligence: triage and severity
│   ├── root_cause_agent.py     #   2. Root Cause: evidence + hallucination guardrail
│   ├── knowledge_agent.py      #   3. Knowledge: runbook RAG + similar incidents
│   ├── remediation_agent.py    #   4. Remediation: prioritised fixes
│   ├── cookbook_agent.py       #   5. Cookbook: phase-by-phase checklist
│   ├── jira_agent.py           #   6. Jira: ticket draft and creation
│   ├── notification_agent.py   #   7. Notification: Slack Block Kit alert
│   ├── playbook.py             #   rule-based fallback knowledge
│   └── base.py                 #   shared trace helpers
│
├── orchestration/              # LangGraph workflow
│   ├── graph.py                #   nodes, routing, parallel fan-out, approval interrupt
│   └── state.py                #   shared incident state
│
├── llm/client.py               # OpenRouter via LangChain: tool-calling output, cache, cost tracking
├── security/redactor.py        # Security Guard: masks secrets and personal data
├── ingestion/                  # deterministic log parser and event classifier
├── rag/                        # LlamaIndex + LanceDB + FastEmbed ingestion and retrieval
├── integrations/               # Jira Cloud REST and Slack webhook clients
├── storage/history.py          # SQLite incident history + LLM response cache
├── ui/                         # theme, HTML components (escaped), postmortem export
│
├── data/
│   ├── sample_logs/            # 10 demo incident scenarios
│   ├── runbooks/               # 12 SRE runbooks (RAG knowledge base)
│   └── llm_seed_cache.json     # bundled AI answers for the samples (instant, $0)
├── evals/                      # labelled dataset, eval runner, latest results
├── tests/                      # pytest suite (offline)
├── .github/workflows/tests.yml # CI: tests + evals on every push
├── scripts/                    # setup checker, sample-log generator, sample AI answer builder
├── docs/                       # setup guide, demo video script, README screenshots
└── .streamlit/config.toml      # theme, upload limit and performance settings
```

## Limitations and future work
**Known limitations**
- Analyses one log file at a time; it doesn't yet correlate logs with metrics or traces.
- The 10 evaluation scenarios are synthetic (realistic, but generated). Accuracy on messy real-world logs needs a larger labelled set.
- Incident history and the LLM cache use SQLite; on Streamlit Community Cloud they reset when the app restarts.
- No sign-in: a deployed instance is shared by everyone who has the link (protected by the AI limits above).
- An uncached analysis takes about 35–45 seconds, mostly waiting for the LLM.

**Next steps**
- **Live log sources:** pull directly from CloudWatch, Loki, Datadog or Kubernetes instead of uploading files.
- **Find the bad change:** link the deploy marker on the timeline to the exact GitHub commit or pull request.
- **Approve from Slack:** Approve and Decline buttons inside the Slack alert.
- **Learn from feedback:** 👍/👎 on each root cause, stored in LangSmith and turned into new eval cases.
- **Production hardening:** sign-in, Postgres instead of SQLite, a Docker image and faster triage with smaller prompts.

## Demo video
▶️ **[Watch the demo on Loom](https://www.loom.com/share/f9d1ff4c01984af492b23d262834000b)** (about 3 minutes)

Script and shot list: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)

## License
[MIT](LICENSE)
