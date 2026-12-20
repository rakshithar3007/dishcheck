from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models import Dish
from backend.services.knowledge_builder import enrich_and_sync_knowledge, normalize_nutrition_info


def _parse_optional_float(raw: str | None, field: str, dish_id: str) -> float | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        val = float(s)
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value for {field} on dish_id={dish_id}: {s!r}") from exc
    if val < 0:
        raise ValueError(f"Negative value not allowed for {field} on dish_id={dish_id}: {val}")
    return val


def import_nutrition_csv(
    db: Session,
    csv_path: Path,
    restaurant_id: str = "mr-biriyaniwala",
    apply: bool = False,
) -> dict[str, Any]:
    """Validate and idempotently import simulated_demo nutrition_info from CSV.

    Dry-run by default (apply=False). Rejects duplicate IDs, unknown IDs, and invalid numbers.
    """
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    seen_ids: set[str] = set()
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id, Dish.is_archived.is_(False)).all()
    dish_by_id = {d.id: d for d in dishes}

    updates: list[tuple[Dish, dict[str, Any] | None]] = []
    populated_count = 0
    blank_count = 0

    for row in rows:
        did = (row.get("dish_id") or "").strip()
        if not did:
            raise ValueError("CSV row missing dish_id.")
        if did in seen_ids:
            raise ValueError(f"Duplicate dish_id in CSV: {did}")
        seen_ids.add(did)

        if did not in dish_by_id:
            raise ValueError(f"Unknown dish_id not found in menu: {did}")

        cal = _parse_optional_float(row.get("calories_kcal"), "calories_kcal", did)
        prot = _parse_optional_float(row.get("protein_g"), "protein_g", did)
        sug = _parse_optional_float(row.get("sugar_g"), "sugar_g", did)
        salt = _parse_optional_float(row.get("salt_g"), "salt_g", did)
        serving = (row.get("serving_size_note") or "").strip() or None

        if cal is None and prot is None and sug is None and salt is None:
            nut = None
            blank_count += 1
        else:
            nut = normalize_nutrition_info(
                {
                    "calories_kcal": cal,
                    "protein_g": prot,
                    "sugar_g": sug,
                    "salt_g": salt,
                    "serving_size": serving,
                    "source": "simulated_demo",
                    "data_status": "simulated_demo",
                    "verification_status": "simulated_demo",
                }
            )
            populated_count += 1

        updates.append((dish_by_id[did], nut))

    updated_count = 0
    if apply:
        for dish, nut in updates:
            km = dict(dish.knowledge_meta or {})
            if km.get("nutrition_info") != nut:
                km["nutrition_info"] = nut
                dish.knowledge_meta = km
                updated_count += 1
        db.commit()
        enrich_and_sync_knowledge(db, restaurant_id)

    return {
        "mode": "apply" if apply else "dry_run",
        "total_rows": len(rows),
        "populated_rows": populated_count,
        "blank_rows": blank_count,
        "updated_dishes": updated_count if apply else 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Import DishCheck simulated_demo nutrition CSV.")
    parser.add_argument("--csv", default="dish_nutrition_dataset.csv", help="Path to nutrition CSV.")
    parser.add_argument("--restaurant-id", default="mr-biriyaniwala", help="Target restaurant ID.")
    parser.add_argument("--apply", action="store_true", help="Actually write to DB (default is dry-run).")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        res = import_nutrition_csv(db, Path(args.csv), restaurant_id=args.restaurant_id, apply=args.apply)
        print(res)
    finally:
        db.close()


if __name__ == "__main__":
    main()
