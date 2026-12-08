"""Phase 3: Offline ingestion CLI to embed chunks and persist them in ChromaDB."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.config import settings
from src.ingestion.chunker import build_chunks_from_processed, save_chunks
from src.ingestion.loader import load_and_clean_dataset, save_cleaned_dataset
from src.rag.embedder import FastEmbedder
from src.rag.vector_store import ChromaVectorStore


def load_chunks(processed_dir: Path | None = None) -> list[dict[str, Any]]:
    """Load chunks.jsonl from data/processed/, building it first if missing."""
    base_dir = (
        Path(processed_dir)
        if processed_dir is not None
        else settings.dataset_dir.parent / "processed"
    )
    chunks_path = base_dir / "chunks.jsonl"
    if not chunks_path.exists():
        cleaned = load_and_clean_dataset()
        save_cleaned_dataset(cleaned, output_dir=base_dir)
        chunks = build_chunks_from_processed(processed_dir=base_dir)
        save_chunks(chunks, processed_dir=base_dir)
        return chunks

    with chunks_path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def ingest_to_chroma(
    processed_dir: Path | None = None,
    persist_dir: Path | None = None,
) -> int:
    """Embed all chunks with FastEmbed and upsert into local ChromaDB."""
    chunks = load_chunks(processed_dir=processed_dir)
    embedder = FastEmbedder()
    embeddings = embedder.embed_documents([c["text"] for c in chunks])

    store = ChromaVectorStore(persist_dir=persist_dir)
    total = store.upsert_chunks(chunks, embeddings)
    return total


def main() -> None:
    """CLI entrypoint for Phase 3 vector indexing."""
    total = ingest_to_chroma()
    print(
        f"Indexed {total} chunks into ChromaDB at: {settings.chroma_persist_dir}"
    )


if __name__ == "__main__":
    main()
