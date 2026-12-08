"""Phase 4: Metadata-filtered, sentiment-balanced retrieval (no LLM)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

from src.config import settings
from src.rag.embedder import FastEmbedder
from src.rag.vector_store import ChromaVectorStore


@dataclass
class RetrievalResult:
    """Structured output returned by DishCheckRetriever."""

    status: str  # "matched" | "no_match"
    message: str
    restaurant_id: str
    dish_id: str | None
    dish_profile: dict[str, Any] | None = None
    reviews: list[dict[str, Any]] = field(default_factory=list)
    sentiment_breakdown: dict[str, int] = field(default_factory=dict)


class DishCheckRetriever:
    """Free, CPU-only retriever over ChromaDB with strict metadata filtering."""

    def __init__(
        self,
        embedder: FastEmbedder | None = None,
        vector_store: ChromaVectorStore | None = None,
        processed_dir: Path | None = None,
        min_similarity: float = 0.50,
    ) -> None:
        self.embedder = embedder or FastEmbedder()
        self.store = vector_store or ChromaVectorStore()
        self.min_similarity = min_similarity

        base_dir = (
            Path(processed_dir)
            if processed_dir is not None
            else settings.dataset_dir.parent / "processed"
        )
        self._restaurants = {
            r["restaurant_id"]: r
            for r in json.loads(
                (base_dir / "restaurants.json").read_text(encoding="utf-8")
            )
        }
        self._dishes = json.loads(
            (base_dir / "dishes.json").read_text(encoding="utf-8")
        )

    def resolve_dish_id(
        self, restaurant_id: str, query: str
    ) -> str | None:
        """Resolve an unambiguous dish_id from the restaurant's menu if mentioned."""
        q_lower = query.lower()
        matches = [
            d["dish_id"]
            for d in self._dishes
            if d["restaurant_id"] == restaurant_id
            and (
                d["dish_id"].lower() in q_lower
                or d["dish_name"].lower() in q_lower
            )
        ]
        if len(matches) == 1:
            return matches[0]
        return None

    def retrieve(
        self,
        query: str,
        restaurant_id: str,
        *,
        dish_id: str | None = None,
        include_dish_profile: bool = True,
        n_reviews: int = 8,
    ) -> RetrievalResult:
        """Retrieve metadata-filtered dish facts and sentiment-balanced reviews."""
        if not restaurant_id or restaurant_id not in self._restaurants:
            return RetrievalResult(
                status="no_match",
                message="Not enough information available (unknown restaurant_id).",
                restaurant_id=restaurant_id,
                dish_id=dish_id,
            )

        resolved_dish_id = dish_id or self.resolve_dish_id(restaurant_id, query)
        if resolved_dish_id is not None:
            valid_dish_ids = {
                d["dish_id"]
                for d in self._dishes
                if d["restaurant_id"] == restaurant_id
            }
            if resolved_dish_id not in valid_dish_ids:
                return RetrievalResult(
                    status="no_match",
                    message="Not enough information available (unknown dish_id).",
                    restaurant_id=restaurant_id,
                    dish_id=resolved_dish_id,
                )

        query_vec = self.embedder.embed_query(query)

        # 1. Fact/profile lookup via metadata filter (doc_type="dish_profile")
        dish_profile: dict[str, Any] | None = None
        if include_dish_profile:
            profile_hits = self.store.query(
                query_vec,
                restaurant_id=restaurant_id,
                dish_id=resolved_dish_id,
                doc_type="dish_profile",
                n_results=1,
            )
            if profile_hits and profile_hits[0]["similarity"] >= self.min_similarity:
                dish_profile = profile_hits[0]

        # 2. Review lookup via metadata filter (doc_type="review")
        raw_reviews = self.store.query(
            query_vec,
            restaurant_id=restaurant_id,
            dish_id=resolved_dish_id,
            doc_type="review",
            n_results=n_reviews,
        )
        matched_reviews = [
            hit for hit in raw_reviews if hit["similarity"] >= self.min_similarity
        ]

        if not matched_reviews and dish_profile is None:
            return RetrievalResult(
                status="no_match",
                message="Not enough information available.",
                restaurant_id=restaurant_id,
                dish_id=resolved_dish_id,
            )

        sentiment_counts = dict(
            Counter(r["metadata"]["sentiment"] for r in matched_reviews)
        )
        return RetrievalResult(
            status="matched",
            message="Evidence retrieved successfully (synthetic dataset).",
            restaurant_id=restaurant_id,
            dish_id=resolved_dish_id,
            dish_profile=dish_profile,
            reviews=matched_reviews,
            sentiment_breakdown=sentiment_counts,
        )
