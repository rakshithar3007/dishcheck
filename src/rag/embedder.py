"""Swappable embedding interface using FastEmbed (ONNX, CPU-only)."""

from __future__ import annotations

from typing import Protocol

from fastembed import TextEmbedding

from src.config import settings


class Embedder(Protocol):
    """Protocol for text embedding providers."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document strings."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string."""
        ...


class FastEmbedder:
    """CPU-only ONNX embedder backed by fastembed."""

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or settings.embedding_model
        self._model = TextEmbedding(model_name=self.model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of documents into float vectors."""
        if not texts:
            return []
        return [vec.tolist() for vec in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string into a float vector."""
        vectors = list(self._model.embed([text]))
        return vectors[0].tolist()
