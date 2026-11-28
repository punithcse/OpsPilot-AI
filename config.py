"""Central configuration. Values come from environment variables (.env locally,
Streamlit secrets in production). Nothing secret is ever hardcoded here."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
SAMPLE_LOGS_DIR = DATA_DIR / "sample_logs"
RUNBOOKS_DIR = DATA_DIR / "runbooks"
LANCEDB_DIR = DATA_DIR / "lancedb"
DB_PATH = DATA_DIR / "opspilot.db"
EVALS_DIR = ROOT_DIR / "evals"

load_dotenv(ROOT_DIR / ".env", override=False)

# USD per 1M tokens (input, output). Taken from the OpenRouter catalog on 2026-11-28.
MODEL_PRICING: dict[str, tuple[float, float]] = {
    "anthropic/claude-haiku-5.5": (0.10, 0.50),
    "anthropic/claude-sonnet-5.5": (2.00, 10.00),
    "anthropic/claude-opus-5.5": (4.00, 20.00),
    "anthropic/claude-haiku-4.5": (1.00, 5.00),
    "anthropic/claude-sonnet-4.6": (3.00, 15.00),
    "openai/gpt-5.4-mini": (0.75, 4.50),
    "openai/gpt-5.5": (5.00, 30.00),
    "google/gemini-3.5-flash": (1.50, 9.00),
    "google/gemini-3.1-pro-preview": (2.00, 12.00),
}

FAST_MODEL_CHOICES = [
    "anthropic/claude-haiku-5.5",
    "openai/gpt-5.4-mini",
    "google/gemini-3.5-flash",
]
REASONING_MODEL_CHOICES = [
    "anthropic/claude-haiku-5.5",   # budget default: ~20x cheaper than Sonnet
    "anthropic/claude-sonnet-5.5",
    "anthropic/claude-opus-5.5",
    "openai/gpt-5.5",
    "google/gemini-3.1-pro-preview",
]


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


@dataclass(frozen=True)
class Settings:
    openrouter_api_key: str
    openrouter_base_url: str
    fast_model: str
    reasoning_model: str
    langsmith_tracing: bool
    langsmith_api_key: str
    langsmith_project: str
    jira_base_url: str
    jira_email: str
    jira_api_token: str
    jira_project_key: str
    jira_issue_type: str
    slack_webhook_url: str
    embed_model: str
    ai_limit_per_hour: int        # fresh AI analyses per visitor per hour on the host key (0 = unlimited)
    daily_budget_usd: float       # host-key AI spend allowed per day across all visitors (0 = unlimited)

    @property
    def llm_enabled(self) -> bool:
        return bool(self.openrouter_api_key)

    @property
    def jira_enabled(self) -> bool:
        return all([self.jira_base_url, self.jira_email, self.jira_api_token, self.jira_project_key])

    @property
    def slack_enabled(self) -> bool:
        return self.slack_webhook_url.startswith("https://hooks.slack.com/")

    @property
    def langsmith_enabled(self) -> bool:
        return self.langsmith_tracing and bool(self.langsmith_api_key)


def get_settings() -> Settings:
    """Read settings fresh each call so Streamlit secrets / sidebar overrides apply."""
    return Settings(
        openrouter_api_key=_env("OPENROUTER_API_KEY"),
        openrouter_base_url=_env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        fast_model=_env("OPSPILOT_FAST_MODEL", "anthropic/claude-haiku-5.5"),
        reasoning_model=_env("OPSPILOT_REASONING_MODEL", "anthropic/claude-haiku-5.5"),
        langsmith_tracing=_env("LANGSMITH_TRACING", "false").lower() == "true",
        langsmith_api_key=_env("LANGSMITH_API_KEY"),
        langsmith_project=_env("LANGSMITH_PROJECT", "opspilot-ai"),
        jira_base_url=_env("JIRA_BASE_URL").rstrip("/"),
        jira_email=_env("JIRA_EMAIL"),
        jira_api_token=_env("JIRA_API_TOKEN"),
        jira_project_key=_env("JIRA_PROJECT_KEY"),
        jira_issue_type=_env("JIRA_ISSUE_TYPE", "Task"),
        slack_webhook_url=_env("SLACK_WEBHOOK_URL"),
        embed_model=_env("OPSPILOT_EMBED_MODEL", "BAAI/bge-small-en-v1.5"),
        ai_limit_per_hour=_number("OPSPILOT_AI_LIMIT_PER_HOUR", int),
        daily_budget_usd=_number("OPSPILOT_DAILY_BUDGET_USD", float),
    )


def _number(name: str, kind):
    """Optional numeric setting; empty or invalid means 0 (no limit)."""
    try:
        return max(kind(_env(name, "0")), 0)
    except ValueError:
        return kind(0)


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = MODEL_PRICING.get(model, (0.0, 0.0))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000
