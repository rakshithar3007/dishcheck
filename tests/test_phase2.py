"""Phase 2 record-level semantic entity chunking tests."""

import json
from pathlib import Path

from src.ingestion.chunker import build_chunks_from_processed, save_chunks


def test_chunk_counts_and_metadata() -> None:
    """Verify exactly 126 chunks (112 reviews + 14 dish profiles) with valid metadata."""
    chunks = build_chunks_from_processed()
    assert len(chunks) == 126

    review_chunks = [c for c in chunks if c["metadata"]["doc_type"] == "review"]
    dish_chunks = [c for c in chunks if c["metadata"]["doc_type"] == "dish_profile"]
    assert len(review_chunks) == 112
    assert len(dish_chunks) == 14

    chunk_ids = [c["chunk_id"] for c in chunks]
    assert len(chunk_ids) == len(set(chunk_ids))

    for chunk in chunks:
        meta = chunk["metadata"]
        assert meta["restaurant_id"] == "REST001"
        assert meta["dish_id"].startswith("DISH")
        assert meta["is_synthetic"] is True
        assert meta["source_reference"]
        # ChromaDB metadata values must be scalar (str, int, float, bool), never None
        for val in meta.values():
            assert isinstance(val, (str, int, float, bool))


def test_dish_chunk_preserves_null_price_and_unverified_allergens() -> None:
    """Verify dish profile chunks explicitly disclose null prices and unverified allergens."""
    chunks = build_chunks_from_processed()
    dish_chunks = [c for c in chunks if c["metadata"]["doc_type"] == "dish_profile"]
    for chunk in dish_chunks:
        assert "Not provided (null" in chunk["text"]
        assert "not verified by restaurant" in chunk["text"]


def test_save_chunks_creates_jsonl_and_summary(tmp_path: Path) -> None:
    """Verify save_chunks writes chunks.jsonl and chunking_summary.json."""
    chunks = build_chunks_from_processed()
    out_path = save_chunks(chunks, processed_dir=tmp_path)
    assert out_path.exists()
    lines = out_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 126

    summary = json.loads((tmp_path / "chunking_summary.json").read_text(encoding="utf-8"))
    assert summary["total_chunks"] == 126
    assert summary["review_chunks"] == 112
    assert summary["dish_profile_chunks"] == 14
    assert summary["all_synthetic"] is True
