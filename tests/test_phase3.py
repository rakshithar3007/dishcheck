"""Phase 3 FastEmbed + ChromaDB vector store tests."""

from pathlib import Path
import pytest

from src.config import settings
from src.ingestion.ingest import ingest_to_chroma
from src.rag.embedder import FastEmbedder
from src.rag.vector_store import ChromaVectorStore


def test_chroma_collection_persisted_with_126_chunks() -> None:
    """Verify data/chroma exists and holds all 126 chunks."""
    assert settings.chroma_persist_dir.exists()
    store = ChromaVectorStore(persist_dir=settings.chroma_persist_dir)
    assert store.count() == 126


def test_ec005_idempotent_reingestion() -> None:
    """EC-005: Re-running ingestion keeps total count at 126 without duplicates."""
    total = ingest_to_chroma(persist_dir=settings.chroma_persist_dir)
    assert total == 126


def test_filtered_food_search_and_isolation() -> None:
    """Verify restaurant_id and dish_id metadata filtering."""
    embedder = FastEmbedder()
    store = ChromaVectorStore(persist_dir=settings.chroma_persist_dir)
    q_vec = embedder.embed_query("How spicy is Hyderabadi Chicken Dum Biryani?")

    hits = store.query(
        q_vec,
        restaurant_id="REST001",
        dish_id="DISH001",
        n_results=5,
    )
    assert len(hits) == 5
    assert all(h["metadata"]["restaurant_id"] == "REST001" for h in hits)
    assert all(h["metadata"]["dish_id"] == "DISH001" for h in hits)
    assert all(h["metadata"]["is_synthetic"] is True for h in hits)

    empty_hits = store.query(q_vec, restaurant_id="REST999", n_results=5)
    assert empty_hits == []

    with pytest.raises(ValueError, match="restaurant_id"):
        store.query(q_vec, restaurant_id="")
