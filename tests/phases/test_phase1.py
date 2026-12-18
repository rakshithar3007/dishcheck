"""Phase 1 data loading, cleaning, and validation tests."""

import json
from pathlib import Path
import shutil

import pytest

from src.config import settings
from src.ingestion.loader import load_and_clean_dataset, save_cleaned_dataset


def test_load_and_clean_counts_and_nulls() -> None:
    """Verify exact row counts, synthetic flags, and preserved null fields."""
    cleaned = load_and_clean_dataset(settings.dataset_dir)
    assert len(cleaned.restaurants) == 1
    assert len(cleaned.dishes) == 14
    assert len(cleaned.ingredients) == 50
    assert len(cleaned.pricing) == 14
    assert len(cleaned.reviews) == 112

    assert all(p["price_inr"] is None for p in cleaned.pricing)
    assert all(d["price_inr"] is None for d in cleaned.dishes)
    assert all(d["allergens"] is None for d in cleaned.dishes)
    assert all(r["is_synthetic"] is True for r in cleaned.reviews)


def test_save_cleaned_dataset_outputs(tmp_path: Path) -> None:
    """Verify save_cleaned_dataset writes expected JSON/JSONL files."""
    cleaned = load_and_clean_dataset(settings.dataset_dir)
    out_dir = save_cleaned_dataset(cleaned, output_dir=tmp_path)

    for fname in (
        "restaurants.json",
        "dishes.json",
        "ingredients.json",
        "pricing.json",
        "reviews.jsonl",
        "cleaning_summary.json",
    ):
        assert (out_dir / fname).exists()

    summary = json.loads((out_dir / "cleaning_summary.json").read_text(encoding="utf-8"))
    assert summary["validation"] == "PASSED"
    assert summary["row_counts"]["reviews"] == 112


def test_ec001_missing_file_aborts(tmp_path: Path) -> None:
    """EC-001: Missing required dataset file raises FileNotFoundError."""
    shutil.copytree(settings.dataset_dir, tmp_path / "ds")
    (tmp_path / "ds" / "pricing.csv").unlink()
    with pytest.raises(FileNotFoundError):
        load_and_clean_dataset(tmp_path / "ds")


def test_ec002_malformed_jsonl_aborts(tmp_path: Path) -> None:
    """EC-002: Malformed JSONL line fails with line number."""
    ds_dir = tmp_path / "ds"
    shutil.copytree(settings.dataset_dir, ds_dir)
    with (ds_dir / "reviews.jsonl").open("a", encoding="utf-8") as f:
        f.write("{bad json\n")
    with pytest.raises(ValueError, match="Malformed JSON"):
        load_and_clean_dataset(ds_dir)


def test_ec003_duplicate_review_id_aborts(tmp_path: Path) -> None:
    """EC-003: Duplicate review_id fails validation."""
    ds_dir = tmp_path / "ds"
    shutil.copytree(settings.dataset_dir, ds_dir)
    lines = (ds_dir / "reviews.jsonl").read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    second = json.loads(lines[1])
    second["review_id"] = first["review_id"]
    lines[1] = json.dumps(second)
    (ds_dir / "reviews.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate review_id"):
        load_and_clean_dataset(ds_dir)


def test_ec004_non_synthetic_record_aborts(tmp_path: Path) -> None:
    """EC-004: Non-synthetic record fails validation."""
    ds_dir = tmp_path / "ds"
    shutil.copytree(settings.dataset_dir, ds_dir)
    lines = (ds_dir / "reviews.jsonl").read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["is_synthetic"] = False
    lines[0] = json.dumps(first)
    (ds_dir / "reviews.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Non-synthetic"):
        load_and_clean_dataset(ds_dir)
