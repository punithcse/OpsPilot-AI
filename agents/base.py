"""Helpers shared by agents: trace records and prompt-size control."""
from __future__ import annotations

import time
from datetime import datetime

from llm.client import FAILED_USAGE, LAST_ERRORS, LLMResult


def trace_entry(
    agent: str,
    started: float,
    detail: str,
    llm: LLMResult | None = None,
    *,
    mode: str | None = None,
    status: str = "completed",
) -> dict:
    if mode is None:
        mode = ("llm (cached)" if llm.cached else "llm") if llm else "heuristic"
    entry = {
        "agent": agent,
        "status": status,
        "mode": mode,
        "detail": detail,
        "model": llm.model if llm else "-",
        "input_tokens": llm.input_tokens if llm else 0,
        "output_tokens": llm.output_tokens if llm else 0,
        "cost_usd": round(llm.cost_usd, 6) if llm else 0.0,
        "duration_s": round(time.perf_counter() - started, 2),
        "at": datetime.now().strftime("%H:%M:%S"),
    }
    if llm is None and mode == "heuristic" and agent in LAST_ERRORS:
        entry["detail"] += f"  (LLM fallback: {LAST_ERRORS.pop(agent)})"
    if llm is None and agent in FAILED_USAGE:  # still report tokens spent on a failed call
        model, tin, tout, cost = FAILED_USAGE.pop(agent)
        entry.update(model=model, input_tokens=tin, output_tokens=tout, cost_usd=round(cost, 6))
    return entry


def clip(text: str, limit: int = 300) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."
