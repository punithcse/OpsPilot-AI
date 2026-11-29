"""Retrieval returns distinct passages with normalised line endings, even from a messy index."""
from types import SimpleNamespace

from rag import retriever


class _FakeIndex:
    """Mimics an index that was built twice (every passage stored twice), one copy with CRLF endings."""

    def as_retriever(self, similarity_top_k):
        def node(text, score):
            n = SimpleNamespace(metadata={"source": "db.md", "title": "DB"}, get_content=lambda: text)
            return SimpleNamespace(node=n, score=score)

        rows = [node("A\r\nline", 0.9), node("A\nline", 0.9), node("B", 0.8), node("B", 0.8), node("C", 0.7)]
        return SimpleNamespace(retrieve=lambda q: rows[:similarity_top_k])


def test_duplicates_and_line_endings_are_normalised(monkeypatch):
    monkeypatch.setattr(retriever, "_index", _FakeIndex())
    docs = retriever.retrieve("pool exhausted", k=3)
    assert [d["text"] for d in docs] == ["A\nline", "B", "C"]
