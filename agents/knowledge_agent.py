"""Agent 3 - Knowledge Agent.
Retrieves relevant runbook sections (RAG: LlamaIndex + LanceDB) and similar past
incidents (SQLite incident memory). No LLM call needed -> zero token cost."""
from __future__ import annotations

import time

from agents.base import clip, trace_entry
from orchestration.state import IncidentState
from rag import retriever
from storage.history import find_similar_incidents

AGENT = "Knowledge Agent"


def knowledge_agent(state: IncidentState) -> dict:
    started = time.perf_counter()
    rc = state["root_cause"]
    top_sig = state["summary"]["signatures"][0]["signature"] if state["summary"]["signatures"] else ""
    query = f"{rc['category_label']}: {rc['root_cause']} {clip(top_sig, 150)}"

    docs = retriever.retrieve(query, k=4)
    try:
        similar = find_similar_incidents(rc["category"], exclude_id=state.get("incident_id"))
    except Exception:
        similar = []

    knowledge = {
        "query": query,
        "backend": retriever.backend(),
        "documents": docs,
        "similar_incidents": similar,
    }
    sources = sorted({d["source"] for d in docs})
    detail = f"Retrieved {len(docs)} runbook chunks from {', '.join(sources) or 'none'}; {len(similar)} similar past incident(s)"
    return {"knowledge": knowledge, "trace": [trace_entry(AGENT, started, detail, mode="rag")]}
