# OpsPilot AI - Local Setup Guide (step by step)

Everything except step 1 is **optional**. The app works with no keys at all (rule-based mode,
Jira and Slack shown as previews). Add each integration when you are ready and re-run the checker.

> Edit `.env` in one place at a time. If your editor says the file on disk is newer, it was changed
> by a script or another window: reload it before saving, or you may undo those changes.

After every step, run:
```powershell
.\.venv\Scripts\python.exe scripts\check_setup.py
```

---

## 1. Run the app locally (required, about 5 minutes)
```powershell
git clone https://github.com/punithcse/OpsPilot-AI.git
cd OpsPilot-AI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m streamlit run app.py
```
Open http://localhost:8501 and click **Analyze** on any sample incident card.

> Never commit `.env` - it is already in `.gitignore`.

---

## 2. OpenRouter - turns on the AI agents (about 5 minutes)
1. Sign in at https://openrouter.ai and add a few dollars of credit (a full analysis costs a few cents).
2. Go to **Keys -> Create Key**. Give it a credit limit (for example $5).
3. In `.env` set:
   ```
   OPENROUTER_API_KEY=sk-or-...
   ```
4. Run the checker - you should see `OpenRouter key valid` and both models `available`.
5. Restart Streamlit. The sidebar should show a green **LLM - OpenRouter** status.
6. Optional, for a public deployment only: `OPSPILOT_AI_LIMIT_PER_HOUR` (for example `5`) and
   `OPSPILOT_DAILY_BUDGET_USD` (for example `1.00`) cap how much of your key visitors can use.
   Leave them empty locally. Visitors can also paste their own key under **Use your own OpenRouter key**.

---

## 3. Slack - incident alerts (about 10 minutes)
1. If you have no workspace, create a free one at https://slack.com/get-started.
2. Create a channel, for example `#incidents`.
3. Go to https://api.slack.com/apps -> **Create New App -> From scratch**, name it `OpsPilot AI`, pick your workspace.
4. Open **Incoming Webhooks**, switch **Activate Incoming Webhooks** on.
5. Click **Add New Webhook to Workspace**, choose `#incidents`, click **Allow**.
6. Copy the webhook URL (starts with `https://hooks.slack.com/services/...`) into `.env`:
   ```
   SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...
   ```
7. Test it (posts one message to the channel):
   ```powershell
   .\.venv\Scripts\python.exe scripts\check_setup.py --send-slack
   ```

---

## 4. Jira Cloud - incident tickets (about 10 minutes)
1. Sign up for the free plan at https://www.atlassian.com/software/jira/free. You get a site like `https://your-team.atlassian.net`.
2. Use the project Jira creates for you (its key is shown in the board URL and on each ticket, for example `SCRUM`), or create one under **Projects -> Create project -> Kanban** (team-managed is fine). Note the project **key**.
3. Create an API token at https://id.atlassian.com/manage-profile/security/api-tokens -> **Create API token**. Copy it.
4. In `.env` set:
   ```
   JIRA_BASE_URL=https://your-team.atlassian.net
   JIRA_EMAIL=the-email-you-log-in-with
   JIRA_API_TOKEN=...
   JIRA_PROJECT_KEY=SCRUM        # your project key from step 2
   JIRA_ISSUE_TYPE=Task
   ```
5. Run the checker. If it says the issue type is missing, it lists the valid ones - copy one into `JIRA_ISSUE_TYPE`.

---

## 5. LangSmith - agent tracing (about 5 minutes)
1. Sign up at https://smith.langchain.com.
2. **Settings -> API Keys -> Create API Key** (a Personal Access Token is fine).
3. In `.env` set:
   ```
   LANGSMITH_TRACING=true
   LANGSMITH_API_KEY=lsv2_...
   LANGSMITH_PROJECT=opspilot-ai
   ```
4. Restart Streamlit; the sidebar shows **LangSmith - tracing**.
5. Run an analysis, wait up to a minute, then open **Tracing projects -> opspilot-ai**. Each run is named
   `OpsPilot INC-...` (the incident ID shown in the app). Click it to see every agent step with its input,
   output and timing. Runs answered from the cache show the agent steps but no LLM calls; analyse a new log
   to see the full prompts, responses and token counts.

---

## 6. Full end-to-end test
1. Restart Streamlit so it reads the new `.env`.
2. Click **Analyze** on the **Checkout outage** card.
3. In the approval bar under the incident brief, keep both switches on and click **Approve and send**.
4. The brief should show the new Jira key (click it to open the ticket), and `#incidents` should get a message that links to it.
5. Open the **Evals** page and click **Run evaluation suite** for the AI-mode scores (about $0.03 uncached, nearly free when cached).

## Troubleshooting
| Problem | Fix |
|---|---|
| Sidebar still says rule-based mode | Restart Streamlit after editing `.env` |
| `Jira API 400 ... issuetype` | Set `JIRA_ISSUE_TYPE` to a type the checker lists |
| `Jira login failed: HTTP 401` | Use the email you log in to Atlassian with, and a fresh API token |
| Slack `HTTP 404 no_service` | The webhook was revoked - create a new one |
| Sidebar shows **RAG - keyword** | The embedding model could not download; check internet, then delete `data/lancedb` and restart |
| No runs in LangSmith | Wait a minute and refresh; check the sidebar says **LangSmith - tracing** and `LANGSMITH_PROJECT` matches the project you are looking at |
| **Under the hood** trace shows `rule-based` with `LLM fallback: ...` | Read the error in the trace (usually credit, key or model name) |
