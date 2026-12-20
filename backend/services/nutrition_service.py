"""Ingredient-Based Automatic Dish Nutrition Calculation Engine."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.data.nutrition_reference import REFERENCE_INGREDIENTS
from backend.models import (
    Dish,
    DishIngredient,
    DishNutrition,
    IngredientNutrition,
    NutritionCalculationHistory,
)

NUTRIENT_FIELDS = (
    "calories_kcal",
    "protein_g",
    "carbs_g",
    "total_fat_g",
    "saturated_fat_g",
    "total_sugar_g",
    "added_sugar_g",
    "fibre_g",
    "sodium_mg",
    "salt_g",
)
SOURCE_VERSION = "IFCT2017+USDA-v1"
HIGH_PROTEIN_THRESHOLD_G = 18.0
MODERATE_PROTEIN_THRESHOLD_G = 10.0
LOWER_SUGAR_THRESHOLD_G = 6.0
LOWER_SODIUM_THRESHOLD_MG = 500.0

RAW_DISCLAIMER = (
    "Calculated from recorded raw ingredient quantities using IFCT 2017 / USDA FoodData Central "
    "reference data. Actual values may vary with preparation, cooking oil absorption, and portioning. "
    "Informational only — not medical advice."
)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    return Decimal(str(val))


def seed_reference_ingredients(db: Session) -> dict[str, IngredientNutrition]:
    """Idempotently seed normalized IFCT 2017 / USDA reference ingredients."""
    existing = {
        r.normalized_name: r
        for r in db.query(IngredientNutrition).filter(IngredientNutrition.restaurant_id.is_(None)).all()
    }
    added = 0
    for item in REFERENCE_INGREDIENTS:
        nn = _norm(item["name"])
        if nn in existing:
            continue
        row = IngredientNutrition(
            restaurant_id=None,
            name=item["name"],
            normalized_name=nn,
            category=item.get("category", "general"),
            standard_quantity=Decimal("100.00"),
            standard_unit="g",
            density_g_per_ml=_dec(item.get("density_g_per_ml")),
            piece_weight_g=_dec(item.get("piece_weight_g")),
            tsp_g=_dec(item.get("tsp_g")),
            tbsp_g=_dec(item.get("tbsp_g")),
            cup_g=_dec(item.get("cup_g")),
            calories_kcal=_dec(item.get("calories_kcal")),
            protein_g=_dec(item.get("protein_g")),
            carbs_g=_dec(item.get("carbs_g")),
            total_fat_g=_dec(item.get("total_fat_g")),
            saturated_fat_g=_dec(item.get("saturated_fat_g")),
            total_sugar_g=_dec(item.get("total_sugar_g")),
            added_sugar_g=_dec(item.get("added_sugar_g")),
            fibre_g=_dec(item.get("fibre_g")),
            sodium_mg=_dec(item.get("sodium_mg")),
            salt_g=_dec(item.get("salt_g")),
            nutrition_source=item["nutrition_source"],
            source_reference=item["source_reference"],
            verification_status="verified",
        )
        db.add(row)
        existing[nn] = row
        added += 1
    if added:
        db.commit()
    return existing


def match_reference_ingredient(
    db: Session,
    ingredient_name: str,
    restaurant_id: str | None = None,
) -> IngredientNutrition | None:
    """Match a restaurant ingredient name to restaurant-custom or global reference nutrition."""
    n = _norm(ingredient_name)
    if not n:
        return None
    q = db.query(IngredientNutrition)
    if restaurant_id:
        rest_rows = q.filter(IngredientNutrition.restaurant_id == restaurant_id).all()
        for r in rest_rows:
            if r.normalized_name == n or n in r.normalized_name or r.normalized_name in n:
                return r
    global_rows = q.filter(IngredientNutrition.restaurant_id.is_(None)).all()
    for r in global_rows:
        if r.normalized_name == n:
            return r
    # Token-overlap fallback (e.g. "Hung curd" -> "Hung Yoghurt / Curd", "Paneer" -> "Paneer")
    tokens = set(n.split())
    best: tuple[int, IngredientNutrition] | None = None
    for r in global_rows:
        rtoks = set(r.normalized_name.split())
        overlap = len(tokens & rtoks)
        if overlap > 0 and (best is None or overlap > best[0]):
            best = (overlap, r)
    return best[1] if best else None


def resolve_quantity_to_grams(
    quantity: Decimal | float,
    unit: str,
    ing_ref: IngredientNutrition | None,
    custom_piece_weight_g: Decimal | float | None = None,
) -> tuple[Decimal | None, str | None]:
    """Convert supported units to grams using ingredient-specific density/piece weights."""
    q = Decimal(str(quantity))
    u = (unit or "g").strip().lower()
    if u in ("g", "gram", "grams"):
        return q.quantize(Decimal("0.01")), None
    if u in ("kg", "kilogram", "kilograms"):
        return (q * Decimal("1000")).quantize(Decimal("0.01")), None
    if u in ("ml", "millilitre", "millilitres", "milliliter", "milliliters"):
        if not ing_ref or ing_ref.density_g_per_ml is None:
            return None, "missing_density_for_ml"
        return (q * ing_ref.density_g_per_ml).quantize(Decimal("0.01")), None
    if u in ("l", "litre", "litres", "liter", "liters"):
        if not ing_ref or ing_ref.density_g_per_ml is None:
            return None, "missing_density_for_l"
        return (q * Decimal("1000") * ing_ref.density_g_per_ml).quantize(Decimal("0.01")), None
    if u in ("piece", "pieces", "pc", "pcs"):
        pw = _dec(custom_piece_weight_g) or (ing_ref.piece_weight_g if ing_ref else None)
        if pw is None:
            return None, "missing_piece_weight"
        return (q * pw).quantize(Decimal("0.01")), None
    if u in ("tsp", "teaspoon", "teaspoons"):
        if ing_ref and ing_ref.tsp_g is not None:
            return (q * ing_ref.tsp_g).quantize(Decimal("0.01")), None
        if ing_ref and ing_ref.density_g_per_ml is not None:
            return (q * Decimal("5") * ing_ref.density_g_per_ml).quantize(Decimal("0.01")), None
        return None, "missing_tsp_weight"
    if u in ("tbsp", "tablespoon", "tablespoons"):
        if ing_ref and ing_ref.tbsp_g is not None:
            return (q * ing_ref.tbsp_g).quantize(Decimal("0.01")), None
        if ing_ref and ing_ref.density_g_per_ml is not None:
            return (q * Decimal("15") * ing_ref.density_g_per_ml).quantize(Decimal("0.01")), None
        return None, "missing_tbsp_weight"
    if u in ("cup", "cups"):
        if ing_ref and ing_ref.cup_g is not None:
            return (q * ing_ref.cup_g).quantize(Decimal("0.01")), None
        if ing_ref and ing_ref.density_g_per_ml is not None:
            return (q * Decimal("240") * ing_ref.density_g_per_ml).quantize(Decimal("0.01")), None
        return None, "missing_cup_weight"
    return None, f"unsupported_unit:{u}"


def _compute_from_ingredient_rows(
    db: Session,
    dish: Dish,
    rows: list[DishIngredient],
    servings: Decimal,
) -> dict[str, Any]:
    ref_ids = [r.ingredient_nutrition_id for r in rows if r.ingredient_nutrition_id]
    refs = (
        {x.id: x for x in db.query(IngredientNutrition).filter(IngredientNutrition.id.in_(ref_ids)).all()}
        if ref_ids
        else {}
    )

    totals: dict[str, Decimal | None] = {f: None for f in NUTRIENT_FIELDS}
    missing_fields_by_nutrient: set[str] = set()
    missing_ingredients: list[dict[str, Any]] = []
    contributions: list[dict[str, Any]] = []
    sources_used: set[str] = set()

    for r in rows:
        ref = refs.get(r.ingredient_nutrition_id) if r.ingredient_nutrition_id else None
        if not ref:
            ref = match_reference_ingredient(db, r.ingredient_name, dish.restaurant_id)
            if ref:
                r.ingredient_nutrition_id = ref.id

        grams, conv_err = resolve_quantity_to_grams(r.quantity, r.unit, ref, r.custom_piece_weight_g)
        r.resolved_grams = grams

        if not ref or grams is None or ref.calories_kcal is None:
            reason = conv_err or ("unmapped_ingredient" if not ref else "missing_reference_calories")
            missing_ingredients.append({"ingredient": r.ingredient_name, "reason": reason})
            contributions.append(
                {
                    "ingredient_name": r.ingredient_name,
                    "quantity": float(r.quantity),
                    "unit": r.unit,
                    "resolved_grams": float(grams) if grams is not None else None,
                    "status": "incomplete",
                    "reason": reason,
                }
            )
            continue

        sources_used.add(f"{ref.nutrition_source} ({ref.source_reference})")
        factor = grams / Decimal("100")
        contrib: dict[str, Any] = {
            "ingredient_name": r.ingredient_name,
            "reference_name": ref.name,
            "quantity": float(r.quantity),
            "unit": r.unit,
            "resolved_grams": float(grams),
            "nutrition_source": ref.nutrition_source,
            "verification_status": ref.verification_status,
            "status": "ok",
        }
        for nf in NUTRIENT_FIELDS:
            val_100 = getattr(ref, nf)
            if val_100 is None:
                missing_fields_by_nutrient.add(nf)
                contrib[nf] = None
            else:
                cval = (factor * val_100).quantize(Decimal("0.01"))
                contrib[nf] = float(cval)
                totals[nf] = (totals[nf] or Decimal("0.00")) + cval
        contributions.append(contrib)

    per_serving: dict[str, float | None] = {}
    total_recipe: dict[str, float | None] = {}
    for nf in NUTRIENT_FIELDS:
        if totals[nf] is None or (nf in missing_fields_by_nutrient and totals[nf] is None):
            per_serving[nf] = None
            total_recipe[nf] = None
        else:
            total_recipe[nf] = float(totals[nf].quantize(Decimal("0.01")))
            per_serving[nf] = float((totals[nf] / servings).quantize(Decimal("0.01")))

    ok_count = sum(1 for c in contributions if c["status"] == "ok")
    if ok_count == 0:
        completeness = "unavailable"
    elif missing_ingredients:
        completeness = "partial"
    else:
        completeness = "complete"

    return {
        "total_recipe": total_recipe,
        "per_serving": per_serving,
        "contributions": contributions,
        "missing_ingredients": missing_ingredients,
        "completeness_status": completeness,
        "sources": sorted(sources_used),
    }


def calculate_dish_nutrition(
    db: Session,
    dish: Dish,
    *,
    servings: float | Decimal | None = None,
    serving_size_label: str | None = None,
    cooked_yield_grams: float | Decimal | None = None,
    uses_raw_values: bool = True,
    actor_id: str | None = None,
    action: str = "calculate",
    force_overwrite_verified: bool = False,
) -> DishNutrition:
    """Calculate and persist recipe & per-serving nutrition from DishIngredient rows."""
    seed_reference_ingredients(db)
    existing = db.query(DishNutrition).filter(DishNutrition.dish_id == dish.id).first()
    if existing and existing.verification_status == "verified" and not force_overwrite_verified:
        return existing

    srv = Decimal(str(servings if servings is not None else (existing.servings if existing else 1)))
    if srv <= 0:
        raise HTTPException(status_code=422, detail="Servings must be greater than 0.")

    rows = db.query(DishIngredient).filter(DishIngredient.dish_id == dish.id).all()
    calc = _compute_from_ingredient_rows(db, dish, rows, srv)

    verif_status = "unavailable" if calc["completeness_status"] == "unavailable" else "estimated"
    if not existing:
        existing = DishNutrition(dish_id=dish.id, restaurant_id=dish.restaurant_id)
        db.add(existing)

    existing.servings = srv
    existing.serving_size_label = (serving_size_label or existing.serving_size_label or "1 serving").strip()
    existing.cooked_yield_grams = _dec(cooked_yield_grams) if cooked_yield_grams is not None else existing.cooked_yield_grams
    existing.uses_raw_values = bool(uses_raw_values)
    for nf in NUTRIENT_FIELDS:
        setattr(existing, nf, _dec(calc["per_serving"][nf]))

    existing.total_recipe_json = {
        "total_recipe": calc["total_recipe"],
        "contributions": calc["contributions"],
        "sources": calc["sources"],
    }
    existing.completeness_status = calc["completeness_status"]
    existing.missing_ingredients = calc["missing_ingredients"]
    existing.verification_status = verif_status
    existing.source_version = SOURCE_VERSION
    existing.calculated_at = datetime.now(timezone.utc)

    # Sync concise nutrition summary into dish.knowledge_meta for RAG explanations
    km = dict(dish.knowledge_meta or {})
    km["nutrition_info"] = {
        "per_serving": calc["per_serving"],
        "servings": float(srv),
        "serving_size_label": existing.serving_size_label,
        "verification_status": verif_status,
        "completeness_status": calc["completeness_status"],
        "sources": calc["sources"],
    }
    dish.knowledge_meta = km

    db.add(
        NutritionCalculationHistory(
            dish_id=dish.id,
            restaurant_id=dish.restaurant_id,
            actor_id=actor_id,
            action=action,
            source_version=SOURCE_VERSION,
            snapshot_json={
                "servings": float(srv),
                "per_serving": calc["per_serving"],
                "completeness_status": calc["completeness_status"],
                "verification_status": verif_status,
            },
        )
    )
    db.commit()
    db.refresh(existing)
    return existing


def recalculate_dishes_for_ingredient(
    db: Session,
    ingredient_nutrition_id: str,
    actor_id: str | None = None,
) -> list[str]:
    """Recalculate all dishes referencing a modified ingredient (preserving verified dishes)."""
    dish_ids = sorted(
        {
            r.dish_id
            for r in db.query(DishIngredient)
            .filter(DishIngredient.ingredient_nutrition_id == ingredient_nutrition_id)
            .all()
        }
    )
    recalculated: list[str] = []
    for did in dish_ids:
        dish = db.query(Dish).filter(Dish.id == did).first()
        if not dish:
            continue
        dn = db.query(DishNutrition).filter(DishNutrition.dish_id == did).first()
        if dn and dn.verification_status == "verified":
            continue
        calculate_dish_nutrition(
            db,
            dish,
            actor_id=actor_id,
            action="recalculate_on_ingredient_change",
            force_overwrite_verified=False,
        )
        recalculated.append(did)
    return recalculated


def serialize_dish_nutrition(db: Session, dish: Dish) -> dict[str, Any]:
    dn = db.query(DishNutrition).filter(DishNutrition.dish_id == dish.id).first()
    if not dn or dn.completeness_status == "unavailable":
        return {
            "dish_id": dish.id,
            "dish_name": dish.name,
            "available": False,
            "completeness_status": dn.completeness_status if dn else "unavailable",
            "verification_status": dn.verification_status if dn else "unavailable",
            "servings": float(dn.servings) if dn else 1.0,
            "serving_size_label": dn.serving_size_label if dn else "1 serving",
            "per_serving": None,
            "contributions": [],
            "missing_ingredients": dn.missing_ingredients if dn else [],
            "sources": [],
            "disclaimer": RAW_DISCLAIMER,
        }

    per_serving = {nf: (float(getattr(dn, nf)) if getattr(dn, nf) is not None else None) for nf in NUTRIENT_FIELDS}
    meta = dn.total_recipe_json or {}
    return {
        "dish_id": dish.id,
        "dish_name": dish.name,
        "available": True,
        "completeness_status": dn.completeness_status,
        "verification_status": dn.verification_status,
        "uses_raw_values": dn.uses_raw_values,
        "servings": float(dn.servings),
        "serving_size_label": dn.serving_size_label,
        "cooked_yield_grams": float(dn.cooked_yield_grams) if dn.cooked_yield_grams is not None else None,
        "per_serving": per_serving,
        "total_recipe": meta.get("total_recipe") or {},
        "contributions": meta.get("contributions") or [],
        "missing_ingredients": dn.missing_ingredients or [],
        "sources": meta.get("sources") or [],
        "source_version": dn.source_version,
        "calculated_at": dn.calculated_at.isoformat() if dn.calculated_at else None,
        "disclaimer": RAW_DISCLAIMER,
    }


def simulate_hypothetical_modification(
    db: Session,
    dish: Dish,
    *,
    remove_ingredients: list[str] | None = None,
    scale_ingredients: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Temporarily recalculate dish nutrition without modifying stored recipe records."""
    rows = db.query(DishIngredient).filter(DishIngredient.dish_id == dish.id).all()
    if not rows:
        return {"dish_id": dish.id, "dish_name": dish.name, "available": False, "notice": "No structured recipe ingredients are recorded for this dish yet."}

    dn = db.query(DishNutrition).filter(DishNutrition.dish_id == dish.id).first()
    srv = dn.servings if dn else Decimal("1.00")
    rem_tokens = [_norm(x) for x in (remove_ingredients or []) if _norm(x)]
    scale_map = {_norm(k): float(v) for k, v in (scale_ingredients or {}).items() if _norm(k)}

    temp_rows: list[DishIngredient] = []
    for r in rows:
        rn = _norm(r.ingredient_name)
        if any(tok in rn or rn in tok for tok in rem_tokens):
            continue
        mult = 1.0
        for sk, sv in scale_map.items():
            if sk in rn or rn in sk:
                mult = max(0.0, sv)
                break
        if mult == 0.0:
            continue
        temp_rows.append(
            DishIngredient(
                restaurant_id=r.restaurant_id,
                dish_id=r.dish_id,
                ingredient_nutrition_id=r.ingredient_nutrition_id,
                ingredient_name=r.ingredient_name,
                quantity=(r.quantity * Decimal(str(mult))).quantize(Decimal("0.001")),
                unit=r.unit,
                custom_piece_weight_g=r.custom_piece_weight_g,
            )
        )

    calc = _compute_from_ingredient_rows(db, dish, temp_rows, srv)
    return {
        "dish_id": dish.id,
        "dish_name": dish.name,
        "available": calc["completeness_status"] != "unavailable",
        "is_hypothetical": True,
        "servings": float(srv),
        "per_serving": calc["per_serving"],
        "contributions": calc["contributions"],
        "completeness_status": calc["completeness_status"],
        "disclaimer": RAW_DISCLAIMER,
    }


def calculate_cart_nutrition(
    db: Session,
    restaurant_id: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Sum estimated nutrition across cart items using PostgreSQL DishNutrition records."""
    if not items:
        return {"items_count": 0, "is_complete": True, "incomplete_dishes": [], "totals": {}, "disclaimer": RAW_DISCLAIMER}

    dish_ids = [str(it.get("dish_id") or "") for it in items if it.get("dish_id")]
    dishes = {d.id: d for d in db.query(Dish).filter(Dish.restaurant_id == restaurant_id, Dish.id.in_(dish_ids)).all()}
    nut_map = {n.dish_id: n for n in db.query(DishNutrition).filter(DishNutrition.restaurant_id == restaurant_id, DishNutrition.dish_id.in_(dish_ids)).all()}

    totals: dict[str, float | None] = {nf: 0.0 for nf in NUTRIENT_FIELDS}
    incomplete_dishes: list[str] = []
    counted_dishes = 0

    for it in items:
        did = str(it.get("dish_id") or "")
        qty = max(1, int(it.get("quantity") or 1))
        dish = dishes.get(did)
        dn = nut_map.get(did)
        if not dish or not dn or dn.completeness_status == "unavailable" or dn.calories_kcal is None:
            incomplete_dishes.append(dish.name if dish else did)
            continue
        if dn.completeness_status == "partial":
            incomplete_dishes.append(dish.name)
        counted_dishes += 1
        for nf in NUTRIENT_FIELDS:
            val = getattr(dn, nf)
            if val is None:
                totals[nf] = None if totals[nf] == 0.0 else totals[nf]
            elif totals[nf] is not None:
                totals[nf] = round(totals[nf] + float(val) * qty, 2)

    if counted_dishes == 0:
        totals = {nf: None for nf in NUTRIENT_FIELDS}

    return {
        "items_count": len(items),
        "counted_dishes": counted_dishes,
        "is_complete": len(incomplete_dishes) == 0 and counted_dishes > 0,
        "incomplete_dishes": incomplete_dishes,
        "totals": totals,
        "disclaimer": RAW_DISCLAIMER,
    }


def filter_dishes_by_nutrition(
    db: Session,
    restaurant_id: str,
    *,
    min_protein_g: float | None = None,
    max_calories_kcal: float | None = None,
    max_sugar_g: float | None = None,
    max_sodium_mg: float | None = None,
    is_veg: bool | None = None,
) -> list[dict[str, Any]]:
    """Numerical PostgreSQL filtering on calculated per-serving DishNutrition (missing values never qualify)."""
    q = (
        db.query(Dish, DishNutrition)
        .join(DishNutrition, Dish.id == DishNutrition.dish_id)
        .filter(
            Dish.restaurant_id == restaurant_id,
            Dish.is_archived.is_(False),
            Dish.is_available.is_(True),
            DishNutrition.completeness_status != "unavailable",
        )
    )
    if is_veg is not None:
        q = q.filter(Dish.is_veg.is_(is_veg))
    if min_protein_g is not None:
        q = q.filter(DishNutrition.protein_g.isnot(None), DishNutrition.protein_g >= Decimal(str(min_protein_g)))
    if max_calories_kcal is not None:
        q = q.filter(DishNutrition.calories_kcal.isnot(None), DishNutrition.calories_kcal <= Decimal(str(max_calories_kcal)))
    if max_sugar_g is not None:
        q = q.filter(DishNutrition.total_sugar_g.isnot(None), DishNutrition.total_sugar_g <= Decimal(str(max_sugar_g)))
    if max_sodium_mg is not None:
        q = q.filter(DishNutrition.sodium_mg.isnot(None), DishNutrition.sodium_mg <= Decimal(str(max_sodium_mg)))

    rows = q.order_by(DishNutrition.calories_kcal.asc()).all()
    return [
        {
            "dish_id": d.id,
            "name": d.name,
            "is_veg": d.is_veg,
            "price": float(d.price),
            "image_url": d.image_url,
            "spice_level": d.spice_level,
            "calories_kcal": float(dn.calories_kcal) if dn.calories_kcal is not None else None,
            "protein_g": float(dn.protein_g) if dn.protein_g is not None else None,
            "carbs_g": float(dn.carbs_g) if dn.carbs_g is not None else None,
            "total_fat_g": float(dn.total_fat_g) if dn.total_fat_g is not None else None,
            "total_sugar_g": float(dn.total_sugar_g) if dn.total_sugar_g is not None else None,
            "sodium_mg": float(dn.sodium_mg) if dn.sodium_mg is not None else None,
            "fibre_g": float(dn.fibre_g) if dn.fibre_g is not None else None,
            "verification_status": dn.verification_status,
            "completeness_status": dn.completeness_status,
        }
        for d, dn in rows
    ]


def seed_starter_dish_recipes(db: Session) -> None:
    """Seed structured DishIngredient quantities for core Saffron & Spice dishes when absent, then calculate nutrition."""
    seed_reference_ingredients(db)
    starter_recipes: dict[str, tuple[float, str, list[tuple[str, float, str]]]] = {
        "ajwain-paneer-tikka": (1.0, "1 plate (260g)", [
            ("Paneer", 150, "g"), ("Capsicum / Bell Pepper", 40, "g"), ("Onion", 30, "g"),
            ("Hung Yoghurt / Curd", 50, "g"), ("Cooking Oil (Refined Vegetable)", 10, "ml"),
            ("Ginger-Garlic Paste", 10, "g"), ("Indian Spices Blend (Garam Masala / Chilli / Turmeric)", 5, "g"),
            ("Table Salt", 2, "g"),
        ]),
        "charcoal-tandoori-chicken": (1.0, "1 leg quarter (240g)", [
            ("Chicken (Boneless / Leg)", 200, "g"), ("Hung Yoghurt / Curd", 45, "g"),
            ("Butter", 10, "g"), ("Ginger-Garlic Paste", 12, "g"),
            ("Indian Spices Blend (Garam Masala / Chilli / Turmeric)", 6, "g"), ("Table Salt", 2, "g"),
        ]),
        "hand-minced-lamb-seekh-kebab": (1.0, "2 skewers (220g)", [
            ("Mutton / Goat / Lamb", 180, "g"), ("Onion", 30, "g"), ("Ginger-Garlic Paste", 10, "g"),
            ("Ghee / Clarified Butter", 10, "g"), ("Indian Spices Blend (Garam Masala / Chilli / Turmeric)", 6, "g"),
            ("Table Salt", 2, "g"),
        ]),
        "smoked-chilli-garlic-prawns": (1.0, "6 prawns (190g)", [
            ("Prawns / Shrimp", 160, "g"), ("Butter", 12, "g"), ("Ginger-Garlic Paste", 12, "g"),
            ("Indian Spices Blend (Garam Masala / Chilli / Turmeric)", 4, "g"), ("Table Salt", 1.5, "g"),
        ]),
        "hyderabadi-chicken-dum-biryani": (1.0, "1 handi (450g)", [
            ("Chicken (Boneless / Leg)", 180, "g"), ("Basmati Rice (Raw)", 130, "g"),
            ("Hung Yoghurt / Curd", 40, "g"), ("Onion", 60, "g"), ("Ghee / Clarified Butter", 18, "g"),
            ("Indian Spices Blend (Garam Masala / Chilli / Turmeric)", 6, "g"), ("Table Salt", 2.5, "g"),
        ]),
        "nizami-goat-dum-biryani": (1.0, "1 handi (460g)", [
            ("Mutton / Goat / Lamb", 180, "g"), ("Basmati Rice (Raw)", 130, "g"),
            ("Hung Yoghurt / Curd", 40, "g"), ("Onion", 60, "g"), ("Ghee / Clarified Butter", 20, "g"),
            ("Indian Spices Blend (Garam Masala / Chilli / Turmeric)", 6, "g"), ("Table Salt", 2.5, "g"),
        ]),
        "subz-handi-dum-biryani": (1.0, "1 handi (420g)", [
            ("Basmati Rice (Raw)", 130, "g"), ("Paneer", 60, "g"), ("Green Peas", 40, "g"),
            ("Potato", 60, "g"), ("Onion", 50, "g"), ("Hung Yoghurt / Curd", 40, "g"),
            ("Ghee / Clarified Butter", 15, "g"), ("Table Salt", 2, "g"),
        ]),
        "old-delhi-butter-chicken": (1.0, "1 bowl (320g)", [
            ("Chicken (Boneless / Leg)", 170, "g"), ("Tomato", 120, "g"), ("Butter", 22, "g"),
            ("Heavy Cream", 30, "ml"), ("Cashew Nut", 15, "g"), ("Sugar (White Granulated)", 4, "g"),
            ("Table Salt", 2, "g"),
        ]),
        "24-hour-dal-makhani": (1.0, "1 bowl (300g)", [
            ("Urad Dal (Black Lentil)", 90, "g"), ("Tomato", 80, "g"), ("Butter", 20, "g"),
            ("Heavy Cream", 25, "ml"), ("Ginger-Garlic Paste", 8, "g"), ("Table Salt", 2, "g"),
        ]),
        "roasted-kadai-paneer": (1.0, "1 bowl (300g)", [
            ("Paneer", 150, "g"), ("Capsicum / Bell Pepper", 60, "g"), ("Tomato", 90, "g"),
            ("Onion", 50, "g"), ("Cooking Oil (Refined Vegetable)", 15, "ml"), ("Table Salt", 2, "g"),
        ]),
        "blistered-garlic-butter-naan": (1.0, "1 naan (110g)", [
            ("Refined Wheat Flour (Maida)", 80, "g"), ("Hung Yoghurt / Curd", 15, "g"),
            ("Butter", 12, "g"), ("Ginger-Garlic Paste", 4, "g"), ("Table Salt", 1, "g"),
        ]),
        "flaky-laccha-paratha": (1.0, "1 paratha (115g)", [
            ("Whole Wheat Flour (Atta)", 85, "g"), ("Ghee / Clarified Butter", 16, "g"), ("Table Salt", 1, "g"),
        ]),
        "alphonso-mango-lassi": (1.0, "1 glass (280ml)", [
            ("Hung Yoghurt / Curd", 160, "g"), ("Alphonso Mango Pulp", 80, "g"),
            ("Whole Milk", 40, "ml"), ("Sugar (White Granulated)", 18, "g"),
        ]),
        "chilled-saffron-phirni": (1.0, "1 matka (160g)", [
            ("Whole Milk", 140, "ml"), ("Basmati Rice (Raw)", 22, "g"),
            ("Sugar (White Granulated)", 20, "g"), ("Almond / Pistachio", 8, "g"),
        ]),
        "paneer-butter-masala": (1.0, "1 bowl (310g)", [
            ("Paneer", 150, "g"), ("Tomato", 110, "g"), ("Butter", 20, "g"),
            ("Heavy Cream", 25, "ml"), ("Cashew Nut", 15, "g"), ("Sugar (White Granulated)", 4, "g"),
            ("Table Salt", 2, "g"),
        ]),
        "palak-paneer-lahsuni": (1.0, "1 bowl (300g)", [
            ("Paneer", 140, "g"), ("Spinach (Palak)", 180, "g"), ("Onion", 40, "g"),
            ("Ghee / Clarified Butter", 12, "g"), ("Ginger-Garlic Paste", 10, "g"), ("Table Salt", 2, "g"),
        ]),
        "masala-dosa-classic": (1.0, "1 dosa (240g)", [
            ("Basmati Rice (Raw)", 75, "g"), ("Urad Dal (Black Lentil)", 25, "g"),
            ("Potato", 110, "g"), ("Onion", 30, "g"), ("Ghee / Clarified Butter", 10, "g"), ("Table Salt", 1.5, "g"),
        ]),
        "hot-gulab-jamun": (1.0, "2 pieces (110g)", [
            ("Khoya / Mawa", 55, "g"), ("Refined Wheat Flour (Maida)", 15, "g"),
            ("Sugar (White Granulated)", 32, "g"), ("Ghee / Clarified Butter", 10, "g"),
        ]),
        "belgian-chocolate-brownie": (1.0, "1 piece (110g)", [
            ("Dark Chocolate", 45, "g"), ("Butter", 25, "g"), ("Whole Egg", 1, "piece"),
            ("Sugar (White Granulated)", 25, "g"), ("Refined Wheat Flour (Maida)", 22, "g"),
        ]),
    }

    for did, (servings, label, ings) in starter_recipes.items():
        dish = db.query(Dish).filter(Dish.id == did).first()
        if not dish:
            continue
        has_rows = db.query(DishIngredient).filter(DishIngredient.dish_id == did).count() > 0
        if not has_rows:
            for ing_name, qty, unit in ings:
                ref = match_reference_ingredient(db, ing_name, dish.restaurant_id)
                db.add(
                    DishIngredient(
                        restaurant_id=dish.restaurant_id,
                        dish_id=did,
                        ingredient_nutrition_id=ref.id if ref else None,
                        ingredient_name=ing_name,
                        quantity=Decimal(str(qty)),
                        unit=unit,
                    )
                )
            db.flush()
        if not db.query(DishNutrition).filter(DishNutrition.dish_id == did).first():
            calculate_dish_nutrition(db, dish, servings=servings, serving_size_label=label)

    # Auto-populate remaining menu dishes from their recorded Dish.ingredients so every dish has an estimated baseline
    default_qty_by_cat = {
        "meat": (150, "g"), "seafood": (140, "g"), "egg": (2, "piece"),
        "dairy": (80, "g"), "grain": (100, "g"), "legume": (70, "g"),
        "vegetable": (60, "g"), "fruit": (80, "g"), "nut": (15, "g"),
        "oil": (12, "ml"), "spice": (5, "g"), "sweetener": (22, "g"),
        "sweet": (40, "g"), "condiment": (12, "g"), "dairy_alt": (80, "ml"),
    }
    all_dishes = db.query(Dish).filter(Dish.is_archived.is_(False)).all()
    for d in all_dishes:
        if db.query(DishNutrition).filter(DishNutrition.dish_id == d.id).first():
            continue
        if db.query(DishIngredient).filter(DishIngredient.dish_id == d.id).count() == 0:
            added_any = False
            for raw_ing in (d.ingredients or []):
                ref = match_reference_ingredient(db, str(raw_ing), d.restaurant_id)
                if not ref:
                    continue
                qty, unit = default_qty_by_cat.get(ref.category, (50, "g"))
                db.add(
                    DishIngredient(
                        restaurant_id=d.restaurant_id,
                        dish_id=d.id,
                        ingredient_nutrition_id=ref.id,
                        ingredient_name=str(raw_ing),
                        quantity=Decimal(str(qty)),
                        unit=unit,
                    )
                )
                added_any = True
            if added_any:
                db.flush()
        if db.query(DishIngredient).filter(DishIngredient.dish_id == d.id).count() > 0:
            calculate_dish_nutrition(db, d, servings=1.0, serving_size_label="1 serving")


def answer_nutrition_question(
    db: Session,
    restaurant_id: str,
    question: str,
    *,
    explicit_dish: Dish | None = None,
    cart_items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Answer nutrition, ingredient contribution, what-if, filter, and cart queries strictly from PostgreSQL."""
    ql = (question or "").lower()

    # 1. Cart nutrition query
    if "cart" in ql or "my order" in ql or "basket" in ql:
        if not cart_items:
            return {
                "answer": "Your cart is currently empty, so there is no nutrition summary to calculate. Add dishes to your cart or ask about a specific dish.",
                "structured": {"layout": "insufficient", "heading": "Cart Nutrition Summary", "summary": "Your cart is empty.", "dishes": []},
                "sources": ["postgresql:dish_nutrition"],
            }
        cart_res = calculate_cart_nutrition(db, restaurant_id, cart_items)
        t = cart_res.get("totals") or {}
        if cart_res["counted_dishes"] == 0:
            return {
                "answer": "None of the dishes currently in your cart have calculated nutritional records yet.",
                "structured": {"layout": "insufficient", "heading": "Cart Nutrition Unavailable", "summary": "Missing ingredient nutrition for cart items.", "dishes": []},
                "sources": ["postgresql:dish_nutrition"],
            }
        note = f" (Incomplete: missing data for {', '.join(cart_res['incomplete_dishes'])})" if not cart_res["is_complete"] else ""
        ans = (
            f"Estimated nutrition for your cart ({cart_res['counted_dishes']} dish type(s)){note}: "
            f"{t.get('calories_kcal')} kcal, {t.get('protein_g')} g protein, "
            f"{t.get('carbs_g')} g carbs, {t.get('total_fat_g')} g fat, "
            f"{t.get('total_sugar_g')} g sugar, {t.get('fibre_g')} g fibre, {t.get('sodium_mg')} mg sodium. "
            "These are ingredient-based estimates and may vary with preparation."
        )
        return {
            "answer": ans,
            "structured": {"layout": "multi_dish", "heading": "Cart Nutrition Summary", "summary": ans, "dishes": []},
            "sources": ["postgresql:dish_nutrition"],
        }

    # 2. Hypothetical modification ("without cheese", "reduce oil", "without sugar")
    if explicit_dish is not None and any(k in ql for k in ("without ", "remove ", "reduce ", "less ", "no ")):
        rem: list[str] = []
        scale: dict[str, float] = {}
        m_rem = re.findall(r"(?:without|remove|no)\s+([a-z\s-]{2,24})", ql)
        for phrase in m_rem:
            rem.append(phrase.strip().split(" and ")[0].strip())
        m_red = re.findall(r"(?:reduce|less)\s+(?:the\s+)?([a-z\s-]{2,24})", ql)
        for phrase in m_red:
            scale[phrase.strip().split(" and ")[0].strip()] = 0.5
        sim = simulate_hypothetical_modification(db, explicit_dish, remove_ingredients=rem, scale_ingredients=scale)
        if not sim.get("available"):
            return {
                "answer": f"I don't have structured ingredient quantities for {explicit_dish.name} to simulate that modification.",
                "structured": {"layout": "insufficient", "heading": explicit_dish.name, "summary": "Missing structured ingredient quantities.", "dishes": []},
                "sources": ["postgresql:dish_ingredients"],
            }
        ps = sim["per_serving"]
        ans = (
            f"Hypothetical estimate for {explicit_dish.name} (original recipe unchanged): "
            f"{ps.get('calories_kcal')} kcal, {ps.get('protein_g')} g protein, "
            f"{ps.get('carbs_g')} g carbs, {ps.get('total_fat_g')} g fat, {ps.get('total_sugar_g')} g sugar per serving. "
            "These are temporary ingredient-based estimates."
        )
        return {
            "answer": ans,
            "structured": {"layout": "single_dish", "heading": f"{explicit_dish.name} (Simulated)", "summary": ans, "dishes": []},
            "sources": ["postgresql:dish_ingredients", "postgresql:dish_nutrition"],
        }

    # 3. Single-dish nutrition & ingredient contribution explanation
    if explicit_dish is not None:
        ser = serialize_dish_nutrition(db, explicit_dish)
        if not ser.get("available"):
            return {
                "answer": f"Nutritional information is not yet available for {explicit_dish.name} because its ingredient quantities are incomplete.",
                "structured": {"layout": "insufficient", "heading": f"{explicit_dish.name} · Nutrition Unavailable", "summary": "Missing ingredient nutrition records.", "dishes": []},
                "sources": ["postgresql:dish_nutrition"],
            }
        ps = ser["per_serving"]
        contribs = [c for c in (ser.get("contributions") or []) if c.get("status") == "ok"]
        if any(k in ql for k in ("why", "contribute", "most calories", "comes from", "source of")):
            key = "protein_g" if "protein" in ql else ("total_fat_g" if "fat" in ql else "calories_kcal")
            ranked = sorted(contribs, key=lambda c: float(c.get(key) or 0), reverse=True)[:3]
            parts = [f"{c['ingredient_name']} ({c['quantity']:g} {c['unit']} → {c.get(key)} {'kcal' if key=='calories_kcal' else 'g'})" for c in ranked]
            ans = (
                f"For {explicit_dish.name} ({ser['serving_size_label']}), the top contributors to {key.replace('_', ' ')} are: "
                + "; ".join(parts)
                + f". Total per serving: {ps.get('calories_kcal')} kcal, {ps.get('protein_g')} g protein."
            )
        else:
            ans = (
                f"{explicit_dish.name} ({ser['serving_size_label']}, {ser['verification_status']}) contains approximately "
                f"{ps.get('calories_kcal')} kcal, {ps.get('protein_g')} g protein, {ps.get('carbs_g')} g carbohydrates, "
                f"{ps.get('total_fat_g')} g total fat, {ps.get('total_sugar_g')} g sugar, {ps.get('fibre_g')} g fibre, "
                f"and {ps.get('sodium_mg')} mg sodium per serving, based on its recorded ingredients. "
                "These are ingredient-based estimates and may vary with preparation."
            )
        return {
            "answer": ans,
            "structured": {"layout": "single_dish", "heading": f"{explicit_dish.name} · Nutrition", "summary": ans, "dishes": []},
            "sources": ["postgresql:dish_nutrition", "postgresql:dish_ingredients"],
        }

    # 4. Numerical menu filtering ("high protein", "under 500 calories", "lower sodium", "vegetarian")
    is_veg = True if "vegetarian" in ql or "veg " in ql else (False if "non-veg" in ql or "non veg" in ql else None)
    min_prot = HIGH_PROTEIN_THRESHOLD_G if any(k in ql for k in ("high protein", "more protein", "high-protein", "rich in protein")) else None
    max_cal = None
    m_cal = re.search(r"(?:under|below|less than|max(?:imum)?)\s*(\d{2,4})\s*(?:kcal|cal)", ql)
    if m_cal:
        max_cal = float(m_cal.group(1))
    max_sod = LOWER_SODIUM_THRESHOLD_MG if any(k in ql for k in ("low sodium", "lower sodium", "less sodium")) else None
    max_sug = LOWER_SUGAR_THRESHOLD_G if any(k in ql for k in ("low sugar", "lower sugar", "less sugar")) else None

    if min_prot is not None or max_cal is not None or max_sod is not None or max_sug is not None:
        matches = filter_dishes_by_nutrition(
            db,
            restaurant_id,
            min_protein_g=min_prot,
            max_calories_kcal=max_cal,
            max_sugar_g=max_sug,
            max_sodium_mg=max_sod,
            is_veg=is_veg,
        )
        if not matches:
            return {
                "answer": "No dishes with complete calculated nutrition data matched all of those nutritional filters.",
                "structured": {"layout": "insufficient", "heading": "No Matching Dishes", "summary": "No dishes matched those nutritional thresholds.", "dishes": []},
                "sources": ["postgresql:dish_nutrition"],
            }
        top = matches[:5]
        lines = [f"{m['name']} ({m['calories_kcal']} kcal, {m['protein_g']} g protein, {m['verification_status']})" for m in top]
        ans = "Matching dishes from calculated nutrition records: " + "; ".join(lines) + ". These are ingredient-based estimates."
        return {
            "answer": ans,
            "structured": {"layout": "multi_dish", "heading": "Nutrition-Filtered Dishes", "summary": ans, "dishes": []},
            "sources": ["postgresql:dish_nutrition"],
        }

    return {
        "answer": "Please ask about a specific dish's calories, protein, sugar, sodium, ingredient contributions, or filter by e.g. 'high protein' or 'under 500 kcal'.",
        "structured": {"layout": "insufficient", "heading": "Nutrition Assistant", "summary": "Specify a dish or nutritional filter.", "dishes": []},
        "sources": ["postgresql:dish_nutrition"],
    }


def get_nutrition_audit_report(db: Session, restaurant_id: str) -> dict[str, Any]:
    """Return an audit breakdown of all dishes in the restaurant by nutrition completeness and verification."""
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id, Dish.is_archived.is_(False)).all()
    nut_map = {n.dish_id: n for n in db.query(DishNutrition).filter(DishNutrition.restaurant_id == restaurant_id).all()}
    ing_counts: dict[str, int] = {}
    unmapped_counts: dict[str, int] = {}
    for di in db.query(DishIngredient).filter(DishIngredient.restaurant_id == restaurant_id).all():
        ing_counts[di.dish_id] = ing_counts.get(di.dish_id, 0) + 1
        if not di.ingredient_nutrition_id:
            unmapped_counts[di.dish_id] = unmapped_counts.get(di.dish_id, 0) + 1

    complete, partial, awaiting_qty, awaiting_map, verified, estimated = [], [], [], [], [], []
    for d in dishes:
        dn = nut_map.get(d.id)
        if ing_counts.get(d.id, 0) == 0:
            awaiting_qty.append({"id": d.id, "name": d.name})
        elif unmapped_counts.get(d.id, 0) > 0:
            awaiting_map.append({"id": d.id, "name": d.name})
        if dn and dn.completeness_status == "complete":
            complete.append({"id": d.id, "name": d.name})
        elif dn and dn.completeness_status == "partial":
            partial.append({"id": d.id, "name": d.name})
        if dn and dn.verification_status == "verified":
            verified.append({"id": d.id, "name": d.name})
        elif dn and dn.completeness_status != "unavailable":
            estimated.append({"id": d.id, "name": d.name})

    return {
        "total_dishes": len(dishes),
        "counts": {
            "complete": len(complete),
            "partial": len(partial),
            "awaiting_quantities": len(awaiting_qty),
            "awaiting_mapping": len(awaiting_map),
            "verified": len(verified),
            "estimated": len(estimated),
        },
        "awaiting_quantities": awaiting_qty,
        "awaiting_mapping": awaiting_map,
        "partial": partial,
    }


def export_nutrition_csvs(db: Session, restaurant_id: str, output_dir: str = "data/nutrition") -> dict[str, Any]:
    """Export ingredient_nutrition_reference.csv, dish_recipe_ingredients.csv, and dish_nutrition_summary.csv from DB."""
    import csv
    from pathlib import Path

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    def _s(v: Any) -> str:
        return "" if v is None else str(v)

    ings = (
        db.query(IngredientNutrition)
        .filter((IngredientNutrition.restaurant_id == restaurant_id) | (IngredientNutrition.restaurant_id.is_(None)))
        .order_by(IngredientNutrition.name.asc())
        .all()
    )
    f1 = out_path / "ingredient_nutrition_reference.csv"
    with open(f1, "w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow([
            "ingredient_id", "ingredient_name", "category", "calories_per_100g", "protein_per_100g",
            "carbohydrates_per_100g", "total_fat_per_100g", "saturated_fat_per_100g", "total_sugar_per_100g",
            "added_sugar_per_100g", "fibre_per_100g", "sodium_mg_per_100g", "source", "verification_status",
        ])
        for i in ings:
            w.writerow([
                i.id, i.name, i.category, _s(i.calories_kcal), _s(i.protein_g), _s(i.carbs_g),
                _s(i.total_fat_g), _s(i.saturated_fat_g), _s(i.total_sugar_g), _s(i.added_sugar_g),
                _s(i.fibre_g), _s(i.sodium_mg), i.nutrition_source, i.verification_status,
            ])

    dishes = {d.id: d for d in db.query(Dish).filter(Dish.restaurant_id == restaurant_id, Dish.is_archived.is_(False)).all()}
    dis = db.query(DishIngredient).filter(DishIngredient.restaurant_id == restaurant_id).order_by(DishIngredient.dish_id.asc()).all()
    f2 = out_path / "dish_recipe_ingredients.csv"
    with open(f2, "w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow([
            "dish_id", "dish_name", "ingredient_id", "ingredient_name", "quantity",
            "unit", "grams_equivalent", "quantity_source", "verification_status",
        ])
        for r in dis:
            d = dishes.get(r.dish_id)
            if not d:
                continue
            w.writerow([
                r.dish_id, d.name, r.ingredient_nutrition_id or "", r.ingredient_name,
                float(r.quantity), r.unit, _s(r.resolved_grams), "database_recipe", "estimated",
            ])

    dns = db.query(DishNutrition).filter(DishNutrition.restaurant_id == restaurant_id).order_by(DishNutrition.dish_id.asc()).all()
    f3 = out_path / "dish_nutrition_summary.csv"
    with open(f3, "w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow([
            "dish_id", "dish_name", "servings", "serving_size_label", "calories_kcal", "protein_g",
            "carbohydrates_g", "total_fat_g", "saturated_fat_g", "total_sugar_g", "added_sugar_g",
            "fibre_g", "sodium_mg", "salt_equivalent_g", "calculation_status", "source", "calculated_at",
        ])
        for n in dns:
            d = dishes.get(n.dish_id)
            if not d:
                continue
            w.writerow([
                n.dish_id, d.name, float(n.servings), n.serving_size_label, _s(n.calories_kcal),
                _s(n.protein_g), _s(n.carbs_g), _s(n.total_fat_g), _s(n.saturated_fat_g),
                _s(n.total_sugar_g), _s(n.added_sugar_g), _s(n.fibre_g), _s(n.sodium_mg),
                _s(n.salt_g), f"{n.completeness_status}/{n.verification_status}", n.source_version,
                n.calculated_at.isoformat() if n.calculated_at else "",
            ])

    return {
        "ingredient_nutrition_reference": {"path": str(f1), "rows": len(ings)},
        "dish_recipe_ingredients": {"path": str(f2), "rows": len(dis)},
        "dish_nutrition_summary": {"path": str(f3), "rows": len(dns)},
    }


def import_nutrition_csvs(
    db: Session,
    restaurant_id: str,
    input_dir: str = "data/nutrition",
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Import reference ingredients & dish recipe ingredients without duplicating existing records."""
    import csv
    from pathlib import Path

    in_path = Path(input_dir)
    ing_imported = 0
    rec_updated: set[str] = set()

    f1 = in_path / "ingredient_nutrition_reference.csv"
    if f1.exists():
        for row in csv.DictReader(open(f1, encoding="utf-8")):
            name = (row.get("ingredient_name") or "").strip()
            if not name:
                continue
            existing = db.query(IngredientNutrition).filter(IngredientNutrition.normalized_name == _norm(name)).first()
            if existing:
                continue
            db.add(
                IngredientNutrition(
                    id=(row.get("ingredient_id") or "").strip() or None,
                    restaurant_id=None,
                    name=name,
                    normalized_name=_norm(name),
                    category=(row.get("category") or "general").strip(),
                    calories_kcal=_dec(row.get("calories_per_100g")),
                    protein_g=_dec(row.get("protein_per_100g")),
                    carbs_g=_dec(row.get("carbohydrates_per_100g")),
                    total_fat_g=_dec(row.get("total_fat_per_100g")),
                    saturated_fat_g=_dec(row.get("saturated_fat_per_100g")),
                    total_sugar_g=_dec(row.get("total_sugar_per_100g")),
                    added_sugar_g=_dec(row.get("added_sugar_per_100g")),
                    fibre_g=_dec(row.get("fibre_per_100g")),
                    sodium_mg=_dec(row.get("sodium_mg_per_100g")),
                    nutrition_source=(row.get("source") or "CSV Import").strip(),
                    verification_status=(row.get("verification_status") or "pending_verification").strip(),
                )
            )
            ing_imported += 1
        db.commit()

    f2 = in_path / "dish_recipe_ingredients.csv"
    if f2.exists():
        grouped: dict[str, list[dict[str, str]]] = {}
        for row in csv.DictReader(open(f2, encoding="utf-8")):
            did = (row.get("dish_id") or "").strip()
            if did:
                grouped.setdefault(did, []).append(row)
        for did, rows in grouped.items():
            dish = db.query(Dish).filter(Dish.id == did, Dish.restaurant_id == restaurant_id).first()
            if not dish:
                continue
            dn = db.query(DishNutrition).filter(DishNutrition.dish_id == did).first()
            if dn and dn.verification_status == "verified":
                continue
            db.query(DishIngredient).filter(DishIngredient.dish_id == did).delete()
            for row in rows:
                iname = (row.get("ingredient_name") or "").strip()
                qty = _dec(row.get("quantity"))
                if not iname or qty is None or qty <= 0:
                    continue
                ref = match_reference_ingredient(db, iname, restaurant_id)
                db.add(
                    DishIngredient(
                        restaurant_id=restaurant_id,
                        dish_id=did,
                        ingredient_nutrition_id=ref.id if ref else None,
                        ingredient_name=iname,
                        quantity=qty,
                        unit=(row.get("unit") or "g").strip().lower(),
                    )
                )
            db.flush()
            calculate_dish_nutrition(db, dish, actor_id=actor_id, action="csv_import")
            rec_updated.add(did)

    return {"ingredients_imported": ing_imported, "dishes_recalculated": len(rec_updated)}
