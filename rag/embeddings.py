"""Local, free embeddings for LlamaIndex using FastEmbed (ONNX, CPU-only).
Written as a small adapter because the official llama-index fastembed plugin
pins an old fastembed release that has no Python 3.13 wheels."""
from __future__ import annotations

from typing import Any

from llama_index.core.embeddings import BaseEmbedding
from pydantic import PrivateAttr


class FastEmbedEmbedding(BaseEmbedding):
    model_name: str = "BAAI/bge-small-en-v1.5"
    _model: Any = PrivateAttr(default=None)

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", **kwargs: Any) -> None:
        super().__init__(model_name=model_name, **kwargs)
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name)

    @classmethod
    def class_name(cls) -> str:
        return "OpsPilotFastEmbedEmbedding"

    def _embed(self, texts: list[str]) -> list[list[float]]:
        return [vec.tolist() for vec in self._model.embed(texts)]

    def _get_query_embedding(self, query: str) -> list[float]:
        return [vec.tolist() for vec in self._model.query_embed([query])][0]

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._embed([text])[0]

    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._get_query_embedding(query)

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return self._get_text_embedding(text)
