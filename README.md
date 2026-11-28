# 🛰️ OpsPilot AI — Multi-Agent DevOps Incident Analysis Suite

> From raw application logs to root cause, evidence-backed fixes, a runbook checklist, a Jira ticket and a Slack alert — produced by collaborating AI agents, with a human approving every external action.

**Live demo:** _add your deployment URL here_ · **Demo video:** _add link here_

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
```
Upload ─► Security Guard ─► Log Intelligence ──(healthy)──────────────────────────┐
                                  │ incident                                      │
                                  ▼                                               │
                  Root Cause ─► Knowledge (RAG) ─► Remediation ─► Cookbook        │
                                                                   │              │
                                              ┌────────────────────┴───┐          │
                                              ▼   (parallel)           ▼          │
                                         Jira Agent           Notification Agent  │
                                              └──────────┬─────────────┘          │
                                                         ▼                        │
                                              Human Approval (interrupt)          │
                                         approved │            │ declined         │
                                                  ▼            ▼                  │
                                              Dispatch ─────► Finalize ◄──────────┘
```

## What makes it production-minded
- **Security:** redaction before AI, prompt-injection defence (logs are treated as untrusted data — see the `auth_failure_with_injection.log` sample), human approval for external actions, no automatic infrastructure changes.
- **Cost optimisation:** deterministic parsing and grouping mean the LLM sees a compact summary, not 5,000 raw lines. A cheap model handles triage and checklists, a strong model handles reasoning, and identical prompts come from a SQLite cache at $0. Tokens and $ are shown for every agent.
- **Reliability:** every LLM agent has a deterministic fallback, so the product still works with no API key or during a provider outage. Model output is validated with Pydantic, with a repair retry.
- **Observability:** LangSmith tracing for every agent call plus an in-app agent trace (mode, model, tokens, cost, latency).
- **Evals:** `evals/` scores root-cause accuracy, severity accuracy and evidence verification against labelled scenarios.

## Tech stack
Python · Streamlit · LangGraph · LangChain · OpenRouter · LlamaIndex · LanceDB · FastEmbed · LangSmith · SQLite · Jira Cloud REST API · Slack webhooks

## Run locally
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add your keys (all optional)
streamlit run app.py
```
Without any keys the app runs in **heuristic mode**, which is fully functional for demos. Add `OPENROUTER_API_KEY` to turn on the LLM agents.

### Useful commands
```bash
pytest -q                               # unit + end-to-end workflow tests (offline)
python -m evals.run_evals               # evaluation suite
python -m rag.ingestion                 # rebuild the runbook vector index
python scripts/generate_sample_logs.py  # regenerate demo logs
```

## Configuration
| Variable | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | Enables the LLM agents |
| `OPSPILOT_FAST_MODEL` / `OPSPILOT_REASONING_MODEL` | Model routing (defaults: Claude Haiku 5.5 / Claude Sonnet 5.5) |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | LangSmith tracing |
| `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `JIRA_PROJECT_KEY`, `JIRA_ISSUE_TYPE` | Jira ticket creation |
| `SLACK_WEBHOOK_URL` | Slack alerts |

## Deploy (Streamlit Community Cloud)
1. Push this repo to GitHub.
2. On share.streamlit.io choose **New app**, pick the repo, main file `app.py`, Python 3.12 or 3.13.
3. Under **Advanced settings → Secrets** paste your keys in TOML form, for example `OPENROUTER_API_KEY = "sk-or-..."`.
4. Deploy. The runbook index is built automatically on first start.

## Project structure
```
app.py                  Streamlit dashboard
config.py               settings, model pricing
agents/                 the seven agents + built-in playbook
orchestration/          LangGraph state and graph
ingestion/              deterministic log parser and classifier
security/               redaction
rag/                    LlamaIndex + LanceDB ingestion and retrieval
integrations/           Jira and Slack clients
storage/                SQLite incident history + LLM cache
data/sample_logs/       7 demo incident scenarios
data/runbooks/          SRE runbooks (RAG knowledge base)
evals/                  labelled dataset + eval runner
tests/                  pytest suite
```

## Team
_Add team members and roles here._
