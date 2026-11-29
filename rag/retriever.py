"""Runbook retrieval. Primary path: LlamaIndex + LanceDB vector search.
Fallback path: keyword scoring over the markdown files, so retrieval never
breaks a demo even if the embedding model cannot be downloaded."""
from __future__ import annotations

import logging
import math
import re
import threading
from collections import Counter

from config import LANCEDB_DIR, RUNBOOKS_DIR

log = logging.getLogger(__name__)
_lock = threading.Lock()
_index = None
_backend = "uninitialised"
_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if len(w) > 2]


def _keyword_chunks() -> list[dict]:
    chunks = []
    for path in sorted(RUNBOOKS_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        title = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("# ")), path.name)
        for part in re.split(r"\n(?=## )", text):
            if part.strip():
                chunks.append({"source": path.name, "title": title, "text": part.strip()})
    return chunks


def _keyword_search(query: str, k: int) -> list[dict]:
    chunks = _keyword_chunks()
    docs = [Counter(_tokens(c["text"] + " " + c["title"])) for c in chunks]
    q = set(_tokens(query))
    n = len(docs) or 1
    df = Counter(t for d in docs for t in set(d))
    scored = []
    for chunk, tf in zip(chunks, docs, strict=True):
        score = sum((1 + math.log(tf[t])) * math.log(1 + n / df[t]) for t in q if tf[t])
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda x: -x[0])
    top = scored[:k]
    best = top[0][0] if top else 1
    return [{**c, "score": round(s / best, 3)} for s, c in top]


def _load_index():
    global _index, _backend
    with _lock:
        if _index is not None:
            return _index
        try:
            from llama_index.core import VectorStoreIndex
            from llama_index.vector_stores.lancedb import LanceDBVectorStore

            from rag.ingestion import TABLE_NAME, build_index, get_embed_model, index_is_current

            if not index_is_current():
                build_index()
            store = LanceDBVectorStore(uri=str(LANCEDB_DIR), table_name=TABLE_NAME, mode="read")
            _index = VectorStoreIndex.from_vector_store(store, embed_model=get_embed_model())
            _backend = "LlamaIndex + LanceDB (vector)"
        except Exception as exc:  # embedding download blocked, lancedb error...
            log.warning("Vector index unavailable, using keyword retrieval: %s", exc)
            _index = False
            _backend = f"keyword fallback ({type(exc).__name__})"
        return _index


def backend() -> str:
    return _backend


def warm_up() -> str:
    _load_index()
    return _backend


def retrieve(query: str, k: int = 4) -> list[dict]:
    index = _load_index()
    if index:
        try:
            # fetch extra results and drop duplicate passages, so an index that was (accidentally) built
            # twice still returns the same k distinct passages as a clean one
            results = index.as_retriever(similarity_top_k=k * 2).retrieve(query)
            docs, seen = [], set()
            for r in results:
                text = r.node.get_content().replace("\r\n", "\n")
                if text in seen:
                    continue
                seen.add(text)
                docs.append({
                    "source": r.node.metadata.get("source", "runbook"),
                    "title": r.node.metadata.get("title", ""),
                    "text": text,
                    "score": round(float(r.score or 0.0), 3),
                })
            return docs[:k]
        except Exception as exc:
            log.warning("Vector retrieval failed, using keyword retrieval: %s", exc)
    return _keyword_search(query, k)
