"""Phase 1: Load, validate, and clean the DishCheck AI synthetic dataset."""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.config import settings

REQUIRED_FILES = (
    "dataset_metadata.csv",
    "dataset_validation_report.txt",
    "restaurants.csv",
    "dishes.json",
    "ingredients.csv",
    "pricing.csv",
    "reviews.jsonl",
)

REQUIRED_REVIEW_KEYS = (
    "review_id",
    "restaurant_id",
    "dish_id",
    "dish_name",
    "review_text",
    "overall_rating",
    "sentiment",
    "is_synthetic",
    "source_reference",
)


@dataclass
class CleanedDataset:
    """Container for validated and cleaned DishCheck AI dataset tables."""

    metadata: dict[str, str]
    restaurants: list[dict[str, Any]]
    dishes: list[dict[str, Any]]
    ingredients: list[dict[str, Any]]
    pricing: list[dict[str, Any]]
    reviews: list[dict[str, Any]]


def _clean_str(value: Any, *, empty_as_none: bool = False) -> Any:
    """Trim whitespace from strings and optionally convert empty strings to None."""
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = " ".join(value.strip().split())
        if empty_as_none and cleaned == "":
            return None
        return cleaned
    return value


def _parse_bool(value: Any) -> bool:
    """Parse boolean values strictly from bool or string representations."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def _clean_record(
    record: dict[str, Any],
    *,
    nullable_keys: set[str],
    bool_keys: set[str] = frozenset({"is_synthetic"}),
    int_keys: set[str] = frozenset(),
) -> dict[str, Any]:
    """Normalize a record while preserving null/unverified semantics."""
    cleaned: dict[str, Any] = {}
    for key, val in record.items():
        if key in bool_keys:
            cleaned[key] = _parse_bool(val)
        elif key in int_keys:
            if val is None or (isinstance(val, str) and val.strip() == ""):
                cleaned[key] = None
            else:
                cleaned[key] = int(val)
        elif isinstance(val, list):
            cleaned[key] = [_clean_str(item) for item in val]
        elif key in nullable_keys:
            cleaned[key] = _clean_str(val, empty_as_none=True)
        else:
            cleaned[key] = _clean_str(val, empty_as_none=False)
    return cleaned


def _load_csv(path: Path) -> list[dict[str, str]]:
    """Read a UTF-8 CSV file into a list of dictionaries."""
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_and_clean_dataset(
    dataset_dir: Path | None = None,
) -> CleanedDataset:
    """Load, validate, and clean all files in data/DishCheck_AI_Dataset/."""
    base_dir = Path(dataset_dir) if dataset_dir is not None else settings.dataset_dir

    # EC-001: Verify all required files exist before loading
    for filename in REQUIRED_FILES:
        file_path = base_dir / filename
        if not file_path.exists():
            raise FileNotFoundError(f"Required dataset file missing: {file_path}")

    # Load dataset_metadata.csv
    metadata_rows = _load_csv(base_dir / "dataset_metadata.csv")
    metadata = {
        _clean_str(row["key"]): _clean_str(row["value"])
        for row in metadata_rows
        if row.get("key")
    }

    # Load and clean restaurants.csv
    raw_restaurants = _load_csv(base_dir / "restaurants.csv")
    restaurants = [
        _clean_record(
            row,
            nullable_keys={"restaurant_url", "location"},
        )
        for row in raw_restaurants
    ]

    # Load and clean dishes.json
    with (base_dir / "dishes.json").open("r", encoding="utf-8") as f:
        raw_dishes = json.load(f)
    if not isinstance(raw_dishes, list):
        raise ValueError("dishes.json must contain a JSON array")

    dish_nullable = {
        "preparation_time",
        "contains_dairy",
        "contains_gluten",
        "contains_nuts",
        "allergens",
        "price_inr",
    }
    dishes = [
        _clean_record(row, nullable_keys=dish_nullable, int_keys={"spice_score"})
        for row in raw_dishes
    ]

    # Load and clean ingredients.csv
    raw_ingredients = _load_csv(base_dir / "ingredients.csv")
    ingredients = [
        _clean_record(row, nullable_keys=set()) for row in raw_ingredients
    ]

    # Load and clean pricing.csv (prices must remain null)
    raw_pricing = _load_csv(base_dir / "pricing.csv")
    pricing_nullable = {"price_inr", "last_verified", "source_reference"}
    pricing = [
        _clean_record(row, nullable_keys=pricing_nullable) for row in raw_pricing
    ]

    # Load and clean reviews.jsonl (EC-002: line-by-line JSON validation)
    reviews: list[dict[str, Any]] = []
    reviews_path = base_dir / "reviews.jsonl"
    with reviews_path.open("r", encoding="utf-8") as f:
        for line_num, raw_line in enumerate(f, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Malformed JSON in {reviews_path.name} at line {line_num}: {exc}"
                ) from exc

            for req_key in REQUIRED_REVIEW_KEYS:
                if req_key not in record or record[req_key] in (None, ""):
                    raise ValueError(
                        f"Missing required key {req_key!r} in {reviews_path.name} at line {line_num}"
                    )

            reviews.append(
                _clean_record(
                    record,
                    nullable_keys={"created_at"},
                    int_keys={"overall_rating"},
                )
            )

    _validate_dataset(metadata, restaurants, dishes, ingredients, pricing, reviews)

    return CleanedDataset(
        metadata=metadata,
        restaurants=restaurants,
        dishes=dishes,
        ingredients=ingredients,
        pricing=pricing,
        reviews=reviews,
    )


def _validate_dataset(
    metadata: dict[str, str],
    restaurants: list[dict[str, Any]],
    dishes: list[dict[str, Any]],
    ingredients: list[dict[str, Any]],
    pricing: list[dict[str, Any]],
    reviews: list[dict[str, Any]],
) -> None:
    """Enforce dataset integrity, uniqueness, synthetic flags, and null policies."""
    # EC-003: Uniqueness checks
    restaurant_ids = [r["restaurant_id"] for r in restaurants]
    if len(restaurant_ids) != len(set(restaurant_ids)):
        raise ValueError("Duplicate restaurant_id found in restaurants.csv")

    dish_ids = [d["dish_id"] for d in dishes]
    if len(dish_ids) != len(set(dish_ids)):
        raise ValueError("Duplicate dish_id found in dishes.json")

    review_ids = [r["review_id"] for r in reviews]
    if len(review_ids) != len(set(review_ids)):
        raise ValueError("Duplicate review_id found in reviews.jsonl")

    review_texts = [r["review_text"] for r in reviews]
    if len(review_texts) != len(set(review_texts)):
        raise ValueError("Duplicate review_text found in reviews.jsonl")

    # Referential integrity
    valid_restaurants = set(restaurant_ids)
    valid_dishes = set(dish_ids)
    for d in dishes:
        if d["restaurant_id"] not in valid_restaurants:
            raise ValueError(f"Dish {d['dish_id']} references unknown restaurant_id")
    for rev in reviews:
        if rev["restaurant_id"] not in valid_restaurants:
            raise ValueError(f"Review {rev['review_id']} references unknown restaurant_id")
        if rev["dish_id"] not in valid_dishes:
            raise ValueError(f"Review {rev['review_id']} references unknown dish_id")

    # EC-004: Synthetic provenance must be explicitly True
    for table_name, rows in (
        ("restaurants", restaurants),
        ("dishes", dishes),
        ("ingredients", ingredients),
        ("reviews", reviews),
    ):
        for row in rows:
            if row.get("is_synthetic") is not True:
                raise ValueError(
                    f"Non-synthetic record found in {table_name}: {row}"
                )

    for rev in reviews:
        if not rev.get("source_reference"):
            raise ValueError(
                f"Review {rev['review_id']} missing source_reference"
            )

    # Null pricing policy from dataset_metadata.csv
    for p in pricing:
        if p.get("price_inr") is not None:
            raise ValueError(
                f"Expected null price_inr for {p['dish_id']}, got {p['price_inr']!r}"
            )
    for d in dishes:
        if d.get("price_inr") is not None:
            raise ValueError(
                f"Expected null price_inr in dishes for {d['dish_id']}"
            )

    # Verify expected counts if declared in dataset_metadata.csv
    if "restaurant_count" in metadata:
        expected = int(metadata["restaurant_count"])
        if len(restaurants) != expected:
            raise ValueError(
                f"Expected {expected} restaurants, found {len(restaurants)}"
            )
    if "dish_count" in metadata:
        expected = int(metadata["dish_count"])
        if len(dishes) != expected:
            raise ValueError(f"Expected {expected} dishes, found {len(dishes)}")
    if "review_count" in metadata:
        expected = int(metadata["review_count"])
        if len(reviews) != expected:
            raise ValueError(f"Expected {expected} reviews, found {len(reviews)}")


def save_cleaned_dataset(
    cleaned: CleanedDataset,
    output_dir: Path | None = None,
) -> Path:
    """Persist cleaned dataset tables and a summary report into data/processed/."""
    out_dir = (
        Path(output_dir)
        if output_dir is not None
        else settings.dataset_dir.parent / "processed"
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    (out_dir / "restaurants.json").write_text(
        json.dumps(cleaned.restaurants, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "dishes.json").write_text(
        json.dumps(cleaned.dishes, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "ingredients.json").write_text(
        json.dumps(cleaned.ingredients, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "pricing.json").write_text(
        json.dumps(cleaned.pricing, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    with (out_dir / "reviews.jsonl").open("w", encoding="utf-8") as f:
        for rev in cleaned.reviews:
            f.write(json.dumps(rev, ensure_ascii=False) + "\n")

    sentiment_counts = dict(Counter(r["sentiment"] for r in cleaned.reviews))
    summary = {
        "row_counts": {
            "restaurants": len(cleaned.restaurants),
            "dishes": len(cleaned.dishes),
            "ingredients": len(cleaned.ingredients),
            "pricing": len(cleaned.pricing),
            "reviews": len(cleaned.reviews),
        },
        "sentiment_counts": sentiment_counts,
        "all_synthetic": all(r["is_synthetic"] for r in cleaned.reviews),
        "all_prices_null": all(p["price_inr"] is None for p in cleaned.pricing),
        "validation": "PASSED",
    }
    (out_dir / "cleaning_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return out_dir


def main() -> None:
    """CLI entrypoint for Phase 1 data loading and cleaning."""
    cleaned = load_and_clean_dataset()
    out_dir = save_cleaned_dataset(cleaned)
    print(f"Saved cleaned dataset to: {out_dir}")
    print("Row counts:")
    print(f"  restaurants: {len(cleaned.restaurants)}")
    print(f"  dishes:      {len(cleaned.dishes)}")
    print(f"  ingredients: {len(cleaned.ingredients)}")
    print(f"  pricing:     {len(cleaned.pricing)}")
    print(f"  reviews:     {len(cleaned.reviews)}")


if __name__ == "__main__":
    main()
