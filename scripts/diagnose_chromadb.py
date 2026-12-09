"""Read-only diagnostic script for DishCheck's persistent ChromaDB vector store."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import chromadb
from fastembed import TextEmbedding

from backend.config import settings


def main() -> None:
    chroma_dir = settings.BASE_DIR / "data" / "chroma"
    print(f"Persistence dir: {chroma_dir} (exists={chroma_dir.exists()})")

    t0 = time.perf_counter()
    client = chromadb.PersistentClient(path=str(chroma_dir))
    t1 = time.perf_counter()
    print(f"ChromaDB PersistentClient init: {(t1 - t0) * 1000:.1f} ms")

    cols = client.list_collections()
    print(f"Available collections ({len(cols)}): {[c.name for c in cols]}")
    for c in cols:
        col = client.get_collection(c.name)
        print(f"  - {c.name}: count={col.count()}, metadata={col.metadata}")

    target_name = os.getenv("CHROMA_COLLECTION_NAME_CHECK", "dishcheck_chunks")
    if not any(c.name == target_name for c in cols):
        print(f"WARNING: Target collection '{target_name}' not found!")
        return

    t2 = time.perf_counter()
    col = client.get_collection(target_name)
    t3 = time.perf_counter()
    print(f"Collection '{target_name}' load: {(t3 - t2) * 1000:.1f} ms (count={col.count()})")

    t4 = time.perf_counter()
    embedder = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
    t5 = time.perf_counter()
    q_vec = next(embedder.embed(["Which dishes are vegetarian?"])).tolist()
    t6 = time.perf_counter()
    print(f"Embedder load: {(t5 - t4) * 1000:.1f} ms | Query embed: {(t6 - t5) * 1000:.1f} ms | dim={len(q_vec)}")

    # Test Menu Query (read-only)
    t7 = time.perf_counter()
    res_menu = col.query(
        query_embeddings=[q_vec],
        n_results=3,
        where={"$and": [{"restaurant_id": "mr-biriyaniwala"}, {"chunk_type": "menu_dish"}]},
        include=["metadatas", "distances", "documents"],
    )
    t8 = time.perf_counter()
    print(f"\nMenu query ({(t8 - t7) * 1000:.1f} ms):")
    for cid, dist, meta in zip(res_menu["ids"][0], res_menu["distances"][0], res_menu["metadatas"][0]):
        print(f"  id={cid} distance={dist:.4f} dish={meta.get('dish_name')} veg={meta.get('is_veg')}")

    # Test Review Query (read-only)
    q_rev = next(embedder.embed(["What do customers say about the dishes?"])).tolist()
    t9 = time.perf_counter()
    res_rev = col.query(
        query_embeddings=[q_rev],
        n_results=3,
        where={"$and": [{"restaurant_id": "mr-biriyaniwala"}, {"chunk_type": "dish_evidence"}]},
        include=["metadatas", "distances", "documents"],
    )
    t10 = time.perf_counter()
    print(f"\nReview query ({(t10 - t9) * 1000:.1f} ms):")
    for cid, dist, meta in zip(res_rev["ids"][0], res_rev["distances"][0], res_rev["metadatas"][0]):
        print(f"  id={cid} distance={dist:.4f} dish={meta.get('dish_name')} rating={meta.get('review_rating')}")


if __name__ == "__main__":
    main()
