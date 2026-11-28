"""Evaluation suite: runs every labelled scenario through the full agent graph
(up to the human approval gate) and scores the output.

Metrics
  * category_accuracy - predicted root-cause category == label
  * severity_accuracy - predicted severity within the accepted range
  * mention_rate      - root-cause text mentions the expected concept
  * evidence_rate     - share of incidents with >=1 verified evidence line
Run:  python -m evals.run_evals"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime

from config import EVALS_DIR, SAMPLE_LOGS_DIR, get_settings
from orchestration.graph import build_graph, run_until_approval, total_cost
from storage import history


def run_evals(overrides: dict | None = None) -> dict:
    dataset = json.loads((EVALS_DIR / "dataset.json").read_text(encoding="utf-8"))
    original_db = history.DB_PATH
    history.DB_PATH = EVALS_DIR / "eval_history.db"  # keep eval runs out of the real incident history
    graph = build_graph()
    cases, cost = [], 0.0
    try:
        for case in dataset:
            started = time.perf_counter()
            text = (SAMPLE_LOGS_DIR / case["file"]).read_text(encoding="utf-8")
            _, state = run_until_approval(graph, text, case["file"], overrides)
            rc = state.get("root_cause") or {}
            predicted = rc.get("category", "none")
            severity = state["triage"]["severity"]
            mention_text = f"{rc.get('root_cause', '')} {rc.get('category', '')}".lower()
            mentions = all(re.search(p, mention_text) for p in case["must_mention"])
            cost += total_cost(state)
            cases.append({
                "file": case["file"],
                "expected": case["expected_category"],
                "predicted": predicted,
                "category_ok": predicted == case["expected_category"],
                "severity": severity,
                "severity_ok": severity in case["expected_severity"],
                "mention_ok": mentions,
                "evidence_lines": len(rc.get("evidence", [])),
                "confidence": rc.get("confidence"),
                "seconds": round(time.perf_counter() - started, 1),
            })
    finally:
        history.DB_PATH = original_db

    n = len(cases)
    incidents = [c for c in cases if c["expected"] != "none"]
    result = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "llm" if get_settings().llm_enabled else "heuristic",
        "category_accuracy": sum(c["category_ok"] for c in cases) / n,
        "severity_accuracy": sum(c["severity_ok"] for c in cases) / n,
        "mention_rate": sum(c["mention_ok"] for c in cases) / n,
        "evidence_rate": sum(c["evidence_lines"] > 0 for c in incidents) / max(len(incidents), 1),
        "total_cost_usd": round(cost, 6),
        "cases": cases,
    }
    (EVALS_DIR / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    res = run_evals()
    for c in res["cases"]:
        mark = "PASS" if c["category_ok"] and c["severity_ok"] else "FAIL"
        print(f"{mark}  {c['file']:<36} expected={c['expected']:<16} predicted={c['predicted']:<16} severity={c['severity']}")
    print(f"\nMode: {res['mode']} | category accuracy {res['category_accuracy']:.0%} | "
          f"severity accuracy {res['severity_accuracy']:.0%} | evidence {res['evidence_rate']:.0%} | "
          f"cost ${res['total_cost_usd']:.4f}")
    if "--strict" in sys.argv and (res["category_accuracy"] < 1 or res["severity_accuracy"] < 1):
        sys.exit("Eval regression: not every scenario passed")  # used by CI
