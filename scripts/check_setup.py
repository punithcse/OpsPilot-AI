"""Checks your local setup and every configured integration.

    python scripts/check_setup.py               # read-only checks
    python scripts/check_setup.py --send-slack  # also posts one test message to Slack

Nothing here creates Jira tickets. Secrets are never printed."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests  # noqa: E402

from config import ROOT_DIR, get_settings  # noqa: E402

OK, WARN, FAIL = "[ OK ]", "[SKIP]", "[FAIL]"


def check_env_file() -> None:
    if (ROOT_DIR / ".env").exists():
        print(f"{OK} .env file found")
    else:
        print(f"{WARN} No .env file - copy .env.example to .env and add your keys")


def check_openrouter(s) -> None:
    if not s.llm_enabled:
        print(f"{WARN} OpenRouter: no OPENROUTER_API_KEY - agents will run in rule-based mode")
        return
    try:
        r = requests.get(f"{s.openrouter_base_url}/key", headers={"Authorization": f"Bearer {s.openrouter_api_key}"}, timeout=15)
        if r.status_code == 200:
            data = r.json().get("data", {})
            limit = data.get("limit")
            print(f"{OK} OpenRouter key valid (usage ${data.get('usage', 0):.4f}"
                  + (f", limit ${limit}" if limit is not None else "") + ")")
        else:
            print(f"{FAIL} OpenRouter rejected the key: HTTP {r.status_code}")
            return
        models = {m["id"] for m in requests.get(f"{s.openrouter_base_url}/models", timeout=20).json()["data"]}
        for name, model in (("fast", s.fast_model), ("reasoning", s.reasoning_model)):
            print(f"{OK if model in models else FAIL} {name} model '{model}' "
                  + ("is available" if model in models else "NOT found on OpenRouter"))
    except requests.RequestException as exc:
        print(f"{FAIL} OpenRouter not reachable: {exc}")


def check_langsmith(s) -> None:
    if not s.langsmith_enabled:
        print(f"{WARN} LangSmith: tracing off (set LANGSMITH_TRACING=true and LANGSMITH_API_KEY)")
    else:
        print(f"{OK} LangSmith tracing on, project '{s.langsmith_project}'")


def check_jira(s) -> None:
    if not s.jira_enabled:
        print(f"{WARN} Jira: not configured - tickets will be preview-only")
        return
    auth = (s.jira_email, s.jira_api_token)
    try:
        me = requests.get(f"{s.jira_base_url}/rest/api/3/myself", auth=auth, timeout=15)
        if me.status_code != 200:
            print(f"{FAIL} Jira login failed: HTTP {me.status_code} - check JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN")
            return
        print(f"{OK} Jira login works ({me.json().get('displayName', 'user')})")
        proj = requests.get(f"{s.jira_base_url}/rest/api/3/project/{s.jira_project_key}", auth=auth, timeout=15)
        if proj.status_code != 200:
            print(f"{FAIL} Jira project '{s.jira_project_key}' not found (HTTP {proj.status_code}) - check JIRA_PROJECT_KEY")
            return
        types = [t["name"] for t in proj.json().get("issueTypes", [])]
        if s.jira_issue_type in types:
            print(f"{OK} Jira project '{s.jira_project_key}' has issue type '{s.jira_issue_type}'")
        else:
            print(f"{FAIL} Issue type '{s.jira_issue_type}' not in project. Set JIRA_ISSUE_TYPE to one of: {', '.join(types)}")
    except requests.RequestException as exc:
        print(f"{FAIL} Jira not reachable: {exc}")


def check_slack(s, send: bool) -> None:
    if not s.slack_webhook_url:
        print(f"{WARN} Slack: not configured - alerts will be preview-only")
        return
    if not s.slack_enabled:
        print(f"{FAIL} SLACK_WEBHOOK_URL must start with https://hooks.slack.com/")
        return
    if not send:
        print(f"{OK} Slack webhook URL looks valid (run with --send-slack to post a test message)")
        return
    r = requests.post(s.slack_webhook_url, json={"text": ":white_check_mark: OpsPilot AI test message - setup works."}, timeout=15)
    print(f"{OK} Slack test message sent" if r.status_code == 200 else f"{FAIL} Slack returned HTTP {r.status_code}: {r.text[:100]}")


def check_rag() -> None:
    from rag import retriever
    backend = retriever.warm_up()
    docs = retriever.retrieve("database connection pool exhausted", k=1)
    status = OK if docs and "vector" in backend else WARN
    print(f"{status} RAG: {backend}" + (f", top hit {docs[0]['source']}" if docs else ""))


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}")
    settings = get_settings()
    check_env_file()
    check_openrouter(settings)
    check_langsmith(settings)
    check_jira(settings)
    check_slack(settings, send="--send-slack" in sys.argv)
    check_rag()
