"""Jira Cloud REST API v3 client (create issue). Uses an API token with basic auth."""
from __future__ import annotations

import requests

from config import get_settings


def _adf(sections: list[tuple[str, list[str] | str]]) -> dict:
    """Build an Atlassian Document Format body from (heading, text|bullets) pairs."""
    content: list[dict] = []
    for heading, body in sections:
        content.append({"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": heading}]})
        if isinstance(body, list):
            items = [b for b in body if b] or ["-"]
            content.append({
                "type": "bulletList",
                "content": [
                    {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": item[:1000]}]}]}
                    for item in items
                ],
            })
        else:
            content.append({"type": "paragraph", "content": [{"type": "text", "text": (body or "-")[:4000]}]})
    return {"type": "doc", "version": 1, "content": content}


def create_issue(draft: dict) -> dict:
    s = get_settings()
    if not s.jira_enabled:
        return {"status": "skipped", "reason": "Jira is not configured (JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, JIRA_PROJECT_KEY)."}

    fields = {
        "project": {"key": s.jira_project_key},
        "summary": draft["summary"][:250],
        "issuetype": {"name": s.jira_issue_type},
        "description": _adf(draft["sections"]),
        "labels": draft.get("labels", []),
        "priority": {"name": draft["priority"]},
    }
    url = f"{s.jira_base_url}/rest/api/3/issue"
    auth = (s.jira_email, s.jira_api_token)
    try:
        resp = requests.post(url, json={"fields": fields}, auth=auth, timeout=20,
                             headers={"Accept": "application/json"})
        if resp.status_code == 400 and "priority" in resp.text.lower():
            fields.pop("priority")  # priority field not on this project's create screen
            resp = requests.post(url, json={"fields": fields}, auth=auth, timeout=20,
                                 headers={"Accept": "application/json"})
        if resp.status_code >= 300:
            return {"status": "error", "reason": f"Jira API {resp.status_code}: {resp.text[:300]}"}
        key = resp.json()["key"]
        return {"status": "created", "key": key, "url": f"{s.jira_base_url}/browse/{key}"}
    except requests.RequestException as exc:
        return {"status": "error", "reason": f"Jira request failed: {exc}"}
