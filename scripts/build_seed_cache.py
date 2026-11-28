"""Build data/llm_seed_cache.json: the real AI answers for the 10 sample incidents.

The app loads this file into its LLM cache at startup, so clicking a sample is instant, AI-powered
and free, even on a fresh deployment or after a restart (the cloud cache starts empty).

    python scripts/build_seed_cache.py

Runs every sample with the configured models against a temporary database that is pre-filled from
your local caches (data/opspilot.db, evals/eval_history.db), so only cache misses call OpenRouter
(about $0.003 per sample). Re-run it after changing prompts, models or runbooks."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

os.environ["LANGSMITH_TRACING"] = "false"  # building the seed is not an incident worth tracing
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import DB_PATH, EVALS_DIR, SAMPLE_LOGS_DIR, get_settings  # noqa: E402
from storage import history  # noqa: E402

SEED_FILE = history.SEED_FILE


def main() -> None:
    s = get_settings()
    if not s.llm_enabled:
        sys.exit("OPENROUTER_API_KEY is not set: cannot build AI answers.")
    tmp_db = Path(tempfile.mkdtemp()) / "seed.db"
    history.DB_PATH = tmp_db
    history.SEED_FILE = None  # start from local caches only, not from an older seed file
    with history._connect():
        pass  # create schema
    with sqlite3.connect(tmp_db) as dst:
        for src in (DB_PATH, EVALS_DIR / "eval_history.db"):
            if Path(src).exists():
                dst.execute("ATTACH DATABASE ? AS src", (str(src),))
                dst.execute("INSERT OR IGNORE INTO llm_cache SELECT * FROM src.llm_cache")
                dst.commit()
                dst.execute("DETACH DATABASE src")

    used: set[str] = set()
    real_get, real_put = history.cache_get, history.cache_put

    def tracking_get(key):
        row = real_get(key)
        if row:
            used.add(key)
        return row

    def tracking_put(key, *args):
        used.add(key)
        real_put(key, *args)

    history.cache_get, history.cache_put = tracking_get, tracking_put

    from orchestration.graph import build_graph, run_until_approval, total_cost

    graph = build_graph()
    spent = 0.0
    for path in sorted(SAMPLE_LOGS_DIR.glob("*.log")):
        _, state = run_until_approval(graph, path.read_text(encoding="utf-8"), path.name)
        modes = sorted({t["mode"] for t in state["trace"] if t.get("model", "-") != "-"})
        spent += total_cost(state)
        print(f"{path.name:<36} {', '.join(modes) or 'no AI calls'}  ${total_cost(state):.4f}")

    with sqlite3.connect(tmp_db) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(
            f"SELECT key, model, response, input_tokens, output_tokens FROM llm_cache "
            f"WHERE key IN ({','.join('?' * len(used))})", sorted(used))]
    SEED_FILE.write_text(json.dumps({"models": [s.fast_model, s.reasoning_model], "entries": rows}, indent=1),
                         encoding="utf-8")
    print(f"\nWrote {len(rows)} answers to {SEED_FILE.relative_to(SEED_FILE.parents[1])} (new AI spend ${spent:.4f})")


if __name__ == "__main__":
    main()
