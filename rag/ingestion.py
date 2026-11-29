"""Builds the runbook knowledge base: markdown runbooks -> chunks -> local
embeddings -> LanceDB table, orchestrated with LlamaIndex.

Run manually:  python -m rag.ingestion
The app also builds the index automatically on first use."""
from __future__ import annotations

import hashlib
import json
import logging

from config import LANCEDB_DIR, RUNBOOKS_DIR, get_settings

log = logging.getLogger(__name__)
TABLE_NAME = "runbooks"
_MANIFEST = LANCEDB_DIR / "manifest.json"


def runbook_fingerprint() -> str:
    h = hashlib.sha256()
    for path in sorted(RUNBOOKS_DIR.glob("*.md")):
        h.update(path.name.encode())
        h.update(path.read_bytes().replace(b"\r\n", b"\n"))  # same fingerprint on Windows and Linux checkouts
    h.update(get_settings().embed_model.encode())
    return h.hexdigest()


def index_is_current() -> bool:
    try:
        return json.loads(_MANIFEST.read_text())["fingerprint"] == runbook_fingerprint()
    except (OSError, ValueError, KeyError):
        return False


def get_embed_model():
    from rag.embeddings import FastEmbedEmbedding

    return FastEmbedEmbedding(model_name=get_settings().embed_model)


def build_index() -> int:
    """(Re)build the LanceDB index. Returns the number of chunks stored."""
    from llama_index.core import SimpleDirectoryReader, StorageContext, VectorStoreIndex
    from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
    from llama_index.vector_stores.lancedb import LanceDBVectorStore

    LANCEDB_DIR.mkdir(parents=True, exist_ok=True)
    docs = SimpleDirectoryReader(str(RUNBOOKS_DIR), required_exts=[".md"], filename_as_id=True).load_data()
    for doc in docs:
        # Windows checkouts use CRLF line endings; normalise so chunks (and the prompts built from them)
        # are identical on every platform. That keeps the bundled sample answers valid everywhere.
        doc.set_content(doc.get_content().replace("\r\n", "\n"))
        doc.metadata["source"] = doc.metadata.get("file_name", "runbook")
        title = next((ln.lstrip("# ").strip() for ln in doc.text.splitlines() if ln.startswith("# ")), doc.metadata["source"])
        doc.metadata["title"] = title
        doc.excluded_embed_metadata_keys = ["file_path", "file_size", "creation_date", "last_modified_date", "file_type"]

    sections = MarkdownNodeParser().get_nodes_from_documents(docs)
    nodes = SentenceSplitter(chunk_size=512, chunk_overlap=64).get_nodes_from_documents(sections)

    vector_store = LanceDBVectorStore(uri=str(LANCEDB_DIR), table_name=TABLE_NAME, mode="overwrite")
    storage = StorageContext.from_defaults(vector_store=vector_store)
    VectorStoreIndex(nodes, storage_context=storage, embed_model=get_embed_model(), show_progress=False)
    _MANIFEST.write_text(json.dumps({"fingerprint": runbook_fingerprint(), "chunks": len(nodes)}))
    log.info("Indexed %d chunks from %d runbooks", len(nodes), len(docs))
    return len(nodes)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(f"Indexed {build_index()} chunks into {LANCEDB_DIR}")
