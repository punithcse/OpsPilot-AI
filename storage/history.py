"""SQLite persistence: incident history + LLM response cache (cost optimisation)."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from config import DATA_DIR, DB_PATH

_LOCK = threading.Lock()
# Real AI answers for the bundled sample incidents (built by scripts/build_seed_cache.py). Loaded into
# the LLM cache once per database, so sample analyses are instant and free even on a fresh deployment.
SEED_FILE: Path | None = DATA_DIR / "llm_seed_cache.json"
_SEEDED: set[str] = set()
_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    filename TEXT,
    title TEXT,
    severity TEXT,
    category TEXT,
    root_cause TEXT,
    confidence REAL,
    jira_key TEXT,
    jira_url TEXT,
    slack_sent INTEGER DEFAULT 0,
    cost_usd REAL DEFAULT 0,
    report_json TEXT
);
CREATE TABLE IF NOT EXISTS llm_cache (
    key TEXT PRIMARY KEY,
    model TEXT,
    response TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    created_at TEXT
);
"""


@contextmanager
def _connect(db_path: Path | None = None):
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        conn = sqlite3.connect(path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(_SCHEMA)
            _seed_cache(conn, str(path))
            yield conn
            conn.commit()
        finally:
            conn.close()


def _seed_cache(conn: sqlite3.Connection, db_key: str) -> None:
    if db_key in _SEEDED or not SEED_FILE or not SEED_FILE.exists():
        return
    _SEEDED.add(db_key)
    try:
        entries = json.loads(SEED_FILE.read_text(encoding="utf-8")).get("entries", [])
        conn.executemany(
            "INSERT OR IGNORE INTO llm_cache (key, model, response, input_tokens, output_tokens, created_at) "
            "VALUES (:key, :model, :response, :input_tokens, :output_tokens, 'seed')", entries)
    except (OSError, ValueError, sqlite3.Error):
        pass  # a bad seed file must never break the app; samples then run live


# ---------- incidents ----------
def save_incident(incident: dict) -> None:
    with _connect() as conn:
        conn.execute(
            """INSERT INTO incidents (id, created_at, filename, title, severity, category, root_cause,
                   confidence, jira_key, jira_url, slack_sent, cost_usd, report_json)
               VALUES (:id, :created_at, :filename, :title, :severity, :category, :root_cause,
                   :confidence, :jira_key, :jira_url, :slack_sent, :cost_usd, :report_json)
               ON CONFLICT(id) DO UPDATE SET
                   title=excluded.title, severity=excluded.severity, category=excluded.category,
                   root_cause=excluded.root_cause, confidence=excluded.confidence,
                   jira_key=excluded.jira_key, jira_url=excluded.jira_url,
                   slack_sent=excluded.slack_sent, cost_usd=excluded.cost_usd,
                   report_json=excluded.report_json""",
            {
                "id": incident["id"],
                "created_at": incident.get("created_at") or datetime.now().isoformat(timespec="seconds"),
                "filename": incident.get("filename"),
                "title": incident.get("title"),
                "severity": incident.get("severity"),
                "category": incident.get("category"),
                "root_cause": incident.get("root_cause"),
                "confidence": incident.get("confidence"),
                "jira_key": incident.get("jira_key"),
                "jira_url": incident.get("jira_url"),
                "slack_sent": int(bool(incident.get("slack_sent"))),
                "cost_usd": incident.get("cost_usd", 0.0),
                "report_json": json.dumps(incident.get("report", {}), default=str),
            },
        )


def list_incidents(limit: int = 50) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, created_at, filename, title, severity, category, root_cause, confidence, "
            "jira_key, jira_url, slack_sent, cost_usd FROM incidents ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_incident_report(incident_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT report_json FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if not row or not row["report_json"]:
        return None
    report = json.loads(row["report_json"])
    report["incident_id"] = incident_id
    return report


def find_similar_incidents(category: str, exclude_id: str | None = None, limit: int = 3) -> list[dict]:
    """Historical incident memory: earlier incidents with the same root-cause category."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, created_at, title, severity, root_cause, jira_key FROM incidents "
            "WHERE category = ? AND id != ? ORDER BY created_at DESC LIMIT ?",
            (category, exclude_id or "", limit),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------- LLM cache ----------
def cache_get(key: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT response, input_tokens, output_tokens FROM llm_cache WHERE key = ?", (key,)).fetchone()
    return dict(row) if row else None


def cache_put(key: str, model: str, response: str, input_tokens: int, output_tokens: int) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO llm_cache (key, model, response, input_tokens, output_tokens, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (key, model, response, input_tokens, output_tokens, datetime.now().isoformat(timespec="seconds")),
        )
