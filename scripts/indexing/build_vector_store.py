"""Phase 3 RAG Vector Store Pipeline: FastEmbed (BAAI/bge-small-en-v1.5) + ChromaDB.

Embeds all entity-atomic chunks from `processed/chunks.jsonl` locally on CPU
(zero PyTorch, no API key required) and persists them with metadata into `data/chroma/`.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import chromadb
from fastembed import TextEmbedding

BASE_DIR = Path(__file__).resolve().parent.parent.parent
CHUNKS_PATH = BASE_DIR / "data" / "processed" / "chunks.jsonl"
CHROMA_DIR = BASE_DIR / "data" / "chroma"
COLLECTION_NAME = "dishcheck_chunks"
MODEL_NAME = "BAAI/bge-small-en-v1.5"


def sanitize_metadata(raw: dict[str, Any], chunk_type: str) -> dict[str, str | int | float | bool]:
    """Convert chunk metadata into ChromaDB-compatible scalar primitives."""
    clean: dict[str, str | int | float | bool] = {"chunk_type": str(chunk_type)}
    for key, val in (raw or {}).items():
        if val is None:
            continue
        if isinstance(val, list):
            clean[key] = ", ".join(str(x) for x in val)
        elif isinstance(val, (str, int, float, bool)):
            clean[key] = val
        else:
            clean[key] = str(val)
    return clean


def load_chunks(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def build_chroma_store() -> tuple[chromadb.Collection, TextEmbedding, int]:
    """Embed all chunks from processed/chunks.jsonl and store them in data/chroma/."""
    if not CHUNKS_PATH.is_file():
        raise FileNotFoundError(f"Chunks file not found at {CHUNKS_PATH}. Run scripts/build_chunks.py first.")

    chunks = load_chunks(CHUNKS_PATH)
    embedder = TextEmbedding(model_name=MODEL_NAME)

    texts = [c["text"] for c in chunks]
    ids = [c["chunk_id"] for c in chunks]
    metadatas = [sanitize_metadata(c.get("metadata", {}), c.get("chunk_type", "unknown")) for c in chunks]

    embeddings = [vec.tolist() for vec in embedder.embed(texts)]

    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))

    # Recreate collection cleanly so repeated runs stay idempotent and match chunks.jsonl
    existing = [c.name for c in client.list_collections()]
    if COLLECTION_NAME in existing:
        client.delete_collection(name=COLLECTION_NAME)

    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embedding_model": MODEL_NAME},
    )

    batch_size = 100
    for start in range(0, len(ids), batch_size):
        end = start + batch_size
        collection.add(
            ids=ids[start:end],
            documents=texts[start:end],
            embeddings=embeddings[start:end],
            metadatas=metadatas[start:end],
        )

    return collection, embedder, collection.count()


def search_chroma(
    query: str,
    n_results: int = 5,
    restaurant_id: str | None = None,
    embedder: TextEmbedding | None = None,
) -> list[dict[str, Any]]:
    """Query the persisted ChromaDB collection using FastEmbed BGE-small."""
    model = embedder or TextEmbedding(model_name=MODEL_NAME)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(name=COLLECTION_NAME)

    q_vec = next(model.embed([query])).tolist()
    kwargs: dict[str, Any] = {
        "query_embeddings": [q_vec],
        "n_results": n_results,
        "include": ["documents", "metadatas", "distances"],
    }
    if restaurant_id:
        kwargs["where"] = {"restaurant_id": restaurant_id}

    res = collection.query(**kwargs)
    hits: list[dict[str, Any]] = []
    for idx in range(len(res["ids"][0])):
        hits.append(
            {
                "rank": idx + 1,
                "chunk_id": res["ids"][0][idx],
                "distance": round(float(res["distances"][0][idx]), 4),
                "metadata": res["metadatas"][0][idx],
                "document": res["documents"][0][idx],
            }
        )
    return hits


def main() -> None:
    parser = argparse.ArgumentParser(description="Build or query DishCheck ChromaDB vector store.")
    parser.add_argument("--query", default="", help="Optional query string to search after building.")
    parser.add_argument("--restaurant-id", default="", help="Optional restaurant_id filter.")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--search-only", action="store_true", help="Skip rebuild and query existing data/chroma/.")
    args = parser.parse_args()

    embedder: TextEmbedding | None = None
    if not args.search_only:
        _, embedder, count = build_chroma_store()
        print(f"CHROMA_BUILD_COMPLETE: collection={COLLECTION_NAME} count={count} path={CHROMA_DIR}")

    if args.query:
        hits = search_chroma(
            query=args.query,
            n_results=args.top_k,
            restaurant_id=args.restaurant_id or None,
            embedder=embedder,
        )
        print(f"\nSEARCH_RESULTS for '{args.query}':")
        print(json.dumps(hits, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
