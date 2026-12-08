"""Phase 2: Record-level semantic entity chunking for DishCheck AI."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from src.config import settings


def _load_json(path: Path) -> Any:
    """Load a UTF-8 JSON file."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Load a UTF-8 JSONL file into a list of dictionaries."""
    with path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_review_chunk(review: dict[str, Any]) -> dict[str, Any]:
    """Build a self-contained semantic chunk from a single synthetic review."""
    text = (
        f"Dish: {review['dish_name']} ({review['dish_id']})\n"
        f"Restaurant: {review['restaurant_id']}\n"
        f"Review ID: {review['review_id']} | Rating: {review['overall_rating']}/5 | "
        f"Sentiment: {review['sentiment']}\n"
        f"Review: {review['review_text']}\n"
        f"Taste: {review['taste_feedback']}\n"
        f"Spice: {review['spice_feedback']} (Reviewer spice tolerance: {review['spice_tolerance']})\n"
        f"Texture: {review['texture_feedback']}\n"
        f"Portion: {review['portion_feedback']}\n"
        f"Freshness: {review['freshness_feedback']}\n"
        f"Presentation: {review['presentation_feedback']}\n"
        f"Value: {review['value_feedback']}\n"
        f"Provenance: Synthetic test review ({review['source_reference']}), not a real customer review."
    )

    metadata: dict[str, str | int | float | bool] = {
        "doc_type": "review",
        "restaurant_id": review["restaurant_id"],
        "dish_id": review["dish_id"],
        "dish_name": review["dish_name"],
        "review_id": review["review_id"],
        "sentiment": review["sentiment"],
        "overall_rating": int(review["overall_rating"]),
        "spice_tolerance": review["spice_tolerance"],
        "source_reference": review["source_reference"],
        "verification_status": review["verification_status"],
        "is_synthetic": bool(review["is_synthetic"]),
    }

    return {
        "chunk_id": review["review_id"],
        "text": text,
        "metadata": metadata,
    }


def build_dish_chunk(
    dish: dict[str, Any],
    ingredients: list[dict[str, Any]],
    pricing: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a dish-profile chunk with explicit null/unverified disclaimers."""
    ing_names = [row["ingredient"] for row in ingredients] or dish.get("main_ingredients", [])
    spices = ", ".join(dish.get("spices", [])) or "Not specified"
    flavour_notes = ", ".join(dish.get("flavour_notes", [])) or "Not specified"
    price_status = (
        pricing.get("price_verification_status", "not_provided")
        if pricing
        else dish.get("price_verification_status", "not_provided")
    )
    price_display = (
        f"INR {dish['price_inr']}"
        if dish.get("price_inr") is not None
        else f"Not provided (null; status={price_status})"
    )

    text = (
        f"Dish Profile: {dish['dish_name']} ({dish['dish_id']})\n"
        f"Restaurant: {dish['restaurant_id']} | Category: {dish['category']} | "
        f"Cuisine: {dish['cuisine']} | Dietary Type: {dish['dietary_type']}\n"
        f"Description: {dish['description']}\n"
        f"Illustrative Ingredients (unverified, do not use for allergy decisions): {', '.join(ing_names)}\n"
        f"Spices (unverified): {spices}\n"
        f"Cooking Method (unverified): {dish['cooking_method']}\n"
        f"Estimated Spice Level (synthetic estimate): {dish['spice_level']} "
        f"(score {dish['spice_score']}/5, chilli intensity: {dish['chilli_intensity']})\n"
        f"Taste Profile (synthetic estimate): {dish['taste_profile']} | Flavour notes: {flavour_notes}\n"
        f"Texture: {dish['texture']} | Serving Size: {dish['serving_size']} "
        f"(Portion: {dish['portion_description']})\n"
        f"Price: {price_display}\n"
        f"Allergens (dairy/gluten/nuts): Unknown / not verified by restaurant.\n"
        f"Provenance: Synthetic profile estimate ({dish['source_reference']})."
    )

    metadata: dict[str, str | int | float | bool] = {
        "doc_type": "dish_profile",
        "restaurant_id": dish["restaurant_id"],
        "dish_id": dish["dish_id"],
        "dish_name": dish["dish_name"],
        "category": dish["category"],
        "dietary_type": dish["dietary_type"],
        "spice_level": dish["spice_level"],
        "price_verification_status": price_status,
        "ingredient_verification_status": dish["ingredient_verification_status"],
        "source_reference": dish["source_reference"],
        "is_synthetic": bool(dish["is_synthetic"]),
    }

    return {
        "chunk_id": f"PROFILE:{dish['dish_id']}",
        "text": text,
        "metadata": metadata,
    }


def build_chunks_from_processed(
    processed_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Load cleaned data from data/processed/ and build all 126 semantic chunks."""
    base_dir = (
        Path(processed_dir)
        if processed_dir is not None
        else settings.dataset_dir.parent / "processed"
    )

    dishes = _load_json(base_dir / "dishes.json")
    ingredients = _load_json(base_dir / "ingredients.json")
    pricing_rows = _load_json(base_dir / "pricing.json")
    reviews = _load_jsonl(base_dir / "reviews.jsonl")

    ing_by_dish: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in ingredients:
        ing_by_dish[row["dish_id"]].append(row)

    pricing_by_dish = {row["dish_id"]: row for row in pricing_rows}

    chunks: list[dict[str, Any]] = []
    for dish in dishes:
        chunks.append(
            build_dish_chunk(
                dish=dish,
                ingredients=ing_by_dish.get(dish["dish_id"], []),
                pricing=pricing_by_dish.get(dish["dish_id"]),
            )
        )
    for review in reviews:
        chunks.append(build_review_chunk(review))

    return chunks


def save_chunks(
    chunks: list[dict[str, Any]],
    processed_dir: Path | None = None,
) -> Path:
    """Persist chunks to data/processed/chunks.jsonl and write chunking_summary.json."""
    out_dir = (
        Path(processed_dir)
        if processed_dir is not None
        else settings.dataset_dir.parent / "processed"
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    chunks_path = out_dir / "chunks.jsonl"
    with chunks_path.open("w", encoding="utf-8") as f:
        for chunk in chunks:
            f.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    lengths = [len(c["text"]) for c in chunks]
    review_count = sum(1 for c in chunks if c["metadata"]["doc_type"] == "review")
    dish_count = sum(1 for c in chunks if c["metadata"]["doc_type"] == "dish_profile")

    summary = {
        "strategy": "record_level_semantic_entity_chunking",
        "total_chunks": len(chunks),
        "review_chunks": review_count,
        "dish_profile_chunks": dish_count,
        "min_chars": min(lengths) if lengths else 0,
        "avg_chars": round(sum(lengths) / len(lengths), 1) if lengths else 0,
        "max_chars": max(lengths) if lengths else 0,
        "all_synthetic": all(c["metadata"]["is_synthetic"] is True for c in chunks),
    }
    (out_dir / "chunking_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return chunks_path


def main() -> None:
    """CLI entrypoint for Phase 2 chunking."""
    chunks = build_chunks_from_processed()
    chunks_path = save_chunks(chunks)
    print(f"Saved {len(chunks)} chunks to: {chunks_path}")


if __name__ == "__main__":
    main()
