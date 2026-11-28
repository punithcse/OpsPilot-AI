# Demo Video Script (about 2:45)

**Before recording**
- Run with a real OpenRouter key, and Jira + Slack connected.
- Analyze one or two samples beforehand so the **History** page has data, then click **New analysis**.
- Have four browser tabs ready: the app, the Jira board, the Slack `#incidents` channel, and the `opspilot-ai` project in LangSmith.
- Record from your **local** app: it has Jira and Slack connected (the public deployment shows them as previews only).
- Record at 1920x1080, browser zoom 90%, sidebar open.
- Repeated prompts are answered from cache, so a sample you already analysed finishes almost instantly (at $0). To show the agent pipeline lighting up live, open **Model routing** in the sidebar and pick a reasoning model you have not used for that sample yet (for example Claude Sonnet 5.5, about $0.05 per run).

| Time | On screen | Say |
|---|---|---|
| 0:00-0:20 | Landing page: headline and the three steps | "It's Black Friday and checkout is failing. The on-call engineer has thousands of log lines and no idea where to start. Finding the root cause by hand takes about an hour." |
| 0:20-0:30 | Sidebar status pills (LLM, RAG, Jira, Slack, guardrails) | "OpsPilot AI is a team of AI agents that does that investigation in under a minute." |
| 0:30-1:00 | Click **Analyze** on the **Checkout outage** card; the agent pipeline chips light up one by one with a live timer | "First, a Security Guard redacts passwords, emails and API keys, so nothing sensitive reaches the AI. Then seven agents work together in a LangGraph workflow: log intelligence, root cause, knowledge retrieval, remediation, a runbook writer, and Jira and Slack agents running in parallel." |
| 1:00-1:20 | The **incident brief**: P1, title, root cause, confidence, "Do now" | "In seconds we have the answer: a P1 checkout outage, with the probable root cause, how confident the agent is, and what to do right now." |
| 1:20-1:45 | **Evidence** tab: timeline with the purple *change* marker before the red *first error*, then the evidence log lines | "The timeline shows release v2.14.0 going out just before the errors started. Every claim cites exact log lines, and a guardrail checks each cited line really exists, so it can't make up evidence." |
| 1:45-2:05 | **Fix plan** tab (Do now / Next / Later), tick two checklist items; glance at **Knowledge** | "It pulls the matching runbook from our knowledge base and turns it into prioritised fixes, each with its risk and source, plus a checklist the team can work through. Commands are suggestions only; it never touches production." |
| 2:05-2:30 | Back to the brief: **Approve and send**; the brief shows the Jira key and "Slack alert sent". Switch to the Jira ticket, then Slack | "Nothing leaves the system until a human approves. One click creates the Jira ticket and posts the alert to Slack, with a link to the ticket." |
| 2:30-2:45 | **Under the hood** tab (cost, cache, time per agent), a 3-second cut to the run's trace tree in LangSmith, then the **Evals** page | "Every agent is traced in LangSmith, with tokens and cost. This whole investigation cost [read the AI cost from the brief], and a repeat run costs zero thanks to caching. Our eval suite shows it finds the right root cause across ten incident types." |
| 2:45 | **Export postmortem**, then back to the headline | "And the full postmortem is one click away. OpsPilot AI: from raw logs to resolution in a minute." |

**Backup plan:** if the internet or AI provider fails during a live demo, the app keeps working in rule-based mode. Say "even without the AI provider, the system degrades gracefully" and continue.
