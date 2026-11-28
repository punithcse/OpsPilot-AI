import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Tests never call real LLMs/Jira/Slack and never touch the real database."""
    for var in ("OPENROUTER_API_KEY", "JIRA_BASE_URL", "JIRA_API_TOKEN", "SLACK_WEBHOOK_URL", "LANGSMITH_TRACING",
                "OPSPILOT_AI_LIMIT_PER_HOUR", "OPSPILOT_DAILY_BUDGET_USD"):
        monkeypatch.setenv(var, "")
    from llm import client
    from rag import retriever
    from storage import history
    monkeypatch.setattr(client, "_HOST_SPEND", {})
    monkeypatch.setattr(client, "_USER_KEYS", {})
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(history, "SEED_FILE", None)  # tests control the cache themselves
    monkeypatch.setattr(retriever, "_index", False)  # fast keyword retrieval; vector path tested separately
