"""Local persistent ChromaDB vector store with mandatory restaurant isolation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb

from src.config import settings


class ChromaVectorStore:
    """Wrapper around local persistent ChromaDB with strict metadata filtering."""

    def __init__(
        self,
        persist_dir: Path | None = None,
        collection_name: str | None = None,
    ) -> None:
        self.persist_dir = Path(persist_dir or settings.chroma_persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name or settings.chroma_collection_name
        self._client = chromadb.PersistentClient(path=str(self.persist_dir))
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def count(self) -> int:
        """Return total number of stored vectors in the collection."""
        return self._collection.count()

    def upsert_chunks(
        self,
        chunks: list[dict[str, Any]],
        embeddings: list[list[float]],
    ) -> int:
        """Idempotently upsert chunks and their embeddings by chunk_id."""
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        if not chunks:
            return 0

        ids = [str(c["chunk_id"]) for c in chunks]
        documents = [str(c["text"]) for c in chunks]
        metadatas = [dict(c["metadata"]) for c in chunks]

        self._collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        return self.count()

    def query(
        self,
        query_embedding: list[float],
        restaurant_id: str,
        *,
        dish_id: str | None = None,
        doc_type: str | None = None,
        n_results: int = 8,
    ) -> list[dict[str, Any]]:
        """Query ChromaDB with mandatory restaurant_id filtering."""
        if not restaurant_id or not restaurant_id.strip():
            raise ValueError("restaurant_id is mandatory for retrieval")

        filters: list[dict[str, Any]] = [{"restaurant_id": restaurant_id}]
        if dish_id:
            filters.append({"dish_id": dish_id})
        if doc_type:
            filters.append({"doc_type": doc_type})

        where_clause: dict[str, Any] = (
            filters[0] if len(filters) == 1 else {"$and": filters}
        )

        raw = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where_clause,
            include=["documents", "metadatas", "distances"],
        )

        ids = raw.get("ids", [[]])[0]
        docs = raw.get("documents", [[]])[0]
        metas = raw.get("metadatas", [[]])[0]
        dists = raw.get("distances", [[]])[0]

        results: list[dict[str, Any]] = []
        for chunk_id, doc, meta, dist in zip(ids, docs, metas, dists):
            similarity = round(1.0 - float(dist), 4)
            results.append(
                {
                    "chunk_id": chunk_id,
                    "text": doc,
                    "metadata": meta,
                    "distance": round(float(dist), 4),
                    "similarity": similarity,
                }
            )
        return results
