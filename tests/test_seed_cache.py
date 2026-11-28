"""The bundled sample answers make a fresh deployment answer samples from cache (no AI calls)."""
import json

import pytest

from config import DATA_DIR, SAMPLE_LOGS_DIR
from llm import client
from orchestration.graph import build_graph, run_until_approval, total_cost
from storage import history

SEED = DATA_DIR / "llm_seed_cache.json"


@pytest.mark.skipif(not SEED.exists(), reason="seed file not built")
def test_fresh_database_answers_samples_from_seed(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(history, "SEED_FILE", SEED)
    monkeypatch.setattr(history, "_SEEDED", set())

    def no_network(*a, **k):
        raise AssertionError("the AI was called although the answer is bundled")
    monkeypatch.setattr(client, "_chat_model", no_network)

    text = (SAMPLE_LOGS_DIR / "db_pool_exhaustion.log").read_text(encoding="utf-8")
    _, state = run_until_approval(build_graph(), text, "db_pool_exhaustion.log")
    modes = {t["agent"]: t["mode"] for t in state["trace"]}
    # tests use keyword retrieval, so the later agents (whose prompts include runbook text) may differ;
    # triage and root cause never depend on retrieval and must come from the seed
    assert modes["Log Intelligence Agent"] == "llm (cached)"
    assert modes["Root Cause Agent"] == "llm (cached)"
    assert total_cost(state) == 0


@pytest.mark.skipif(not SEED.exists(), reason="seed file not built")
def test_seed_file_is_well_formed():
    data = json.loads(SEED.read_text(encoding="utf-8"))
    assert data["entries"] and all({"key", "model", "response"} <= set(e) for e in data["entries"])
    for e in data["entries"]:
        json.loads(e["response"])  # every answer is valid JSON


def test_bad_seed_file_never_breaks_the_app(monkeypatch, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(history, "SEED_FILE", bad)
    monkeypatch.setattr(history, "_SEEDED", set())
    assert history.list_incidents() == []
