# Demo Video Script (about 2:45)

**Before recording**
- Run with a real OpenRouter key, and Jira + Slack connected.
- Analyze the checkout sample once beforehand (so the history tab has data), then reload the page.
- Have three browser tabs ready: the app, the Jira board, the Slack `#incidents` channel.
- Record at 1920x1080, browser zoom 90%, sidebar open.

| Time | On screen | Say |
|---|---|---|
| 0:00-0:20 | Open `db_pool_exhaustion.log` preview (3,500 lines) | "It's Black Friday and checkout is failing. The on-call engineer has thousands of log lines and no idea where to start. Finding the root cause by hand takes about an hour." |
| 0:20-0:30 | App home, sidebar status | "OpsPilot AI is a team of AI agents that does that investigation in under a minute." |
| 0:30-1:00 | Click **Analyze incident**; the live agent status list fills in | "First, a Security Guard redacts passwords, emails and API keys, so nothing sensitive reaches the AI. Then seven agents work together in a LangGraph workflow: log intelligence, root cause, knowledge retrieval, remediation, a runbook writer, and Jira and Slack agents running in parallel." |
| 1:00-1:20 | **Overview** tab: timeline chart, severity P1 | "It parsed every line, grouped thousands of errors into a handful of patterns, and rated this a P1." |
| 1:20-1:45 | **Root cause** tab: cause, confidence, evidence table | "The root cause is database connection pool exhaustion, starting right after release v2.14.0. It cites exact log lines, and a guardrail checks that every cited line really exists, so it can't make up evidence." |
| 1:45-2:05 | **Knowledge** then **Remediation** tab | "It pulls the matching runbook from our knowledge base and turns it into prioritised fixes, each with its risk and source. Commands are suggestions only - it never touches production." |
| 2:05-2:30 | **Jira & Slack** tab -> **Approve & execute**; switch to the Jira ticket, then Slack | "Nothing leaves the system until a human approves. One click creates the Jira ticket and posts the alert to Slack, with a link to the ticket." |
| 2:30-2:45 | **Agent trace** (cost column), then **Evals** tab | "Every agent is traced, with tokens and cost. A cheap model handles simple steps and a strong model handles reasoning, so this whole investigation cost just [read the total from the trace] - and a repeat run costs zero thanks to caching. And our eval suite shows it finds the right root cause across ten incident types." |
| 2:45 | Back to the app title | "OpsPilot AI: from raw logs to resolution in a minute." |

**Backup plan:** if the internet or AI provider fails during a live demo, the app keeps working in heuristic mode - say "even without the AI provider, the system degrades gracefully" and continue.
