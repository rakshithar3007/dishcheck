"""Public & Admin API routes for Ingredient-Based Nutrition Calculation, Filtering, Cart Summary & What-If Simulation."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.audit import record_audit
from backend.auth import require_permissions
from backend.database import get_db
from backend.models import (
    AdminUser,
    Dish,
    DishIngredient,
    DishNutrition,
    IngredientNutrition,
    NutritionCalculationHistory,
    Restaurant,
)
from backend.services.nutrition_service import (
    HIGH_PROTEIN_THRESHOLD_G,
    LOWER_SODIUM_THRESHOLD_MG,
    LOWER_SUGAR_THRESHOLD_G,
    MODERATE_PROTEIN_THRESHOLD_G,
    calculate_cart_nutrition,
    calculate_dish_nutrition,
    filter_dishes_by_nutrition,
    match_reference_ingredient,
    recalculate_dishes_for_ingredient,
    seed_reference_ingredients,
    serialize_dish_nutrition,
    simulate_hypothetical_modification,
)

public_nutrition_router = APIRouter(prefix="/api/v1/nutrition", tags=["Public Nutrition API"])
admin_nutrition_router = APIRouter(prefix="/api/admin/nutrition", tags=["Admin Nutrition Management"])


class CartItemIn(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)


class CartNutritionRequest(BaseModel):
    restaurant_slug: str = "mr-biriyaniwala"
    items: list[CartItemIn] = Field(default_factory=list)


class SimulateNutritionRequest(BaseModel):
    restaurant_slug: str = "mr-biriyaniwala"
    dish_id: str
    remove_ingredients: list[str] = Field(default_factory=list)
    scale_ingredients: dict[str, float] = Field(default_factory=dict)


class IngredientCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    category: str = Field(default="general", max_length=64)
    density_g_per_ml: float | None = None
    piece_weight_g: float | None = None
    tsp_g: float | None = None
    tbsp_g: float | None = None
    cup_g: float | None = None
    calories_kcal: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    total_fat_g: float | None = None
    saturated_fat_g: float | None = None
    total_sugar_g: float | None = None
    added_sugar_g: float | None = None
    fibre_g: float | None = None
    sodium_mg: float | None = None
    salt_g: float | None = None
    nutrition_source: str = Field(default="Admin Custom", max_length=120)
    source_reference: str = Field(default="", max_length=240)
    verification_status: str = Field(default="pending_verification", pattern="^(verified|estimated|pending_verification|insufficient_data)$")


class IngredientUpdate(BaseModel):
    name: str | None = None
    category: str | None = None
    density_g_per_ml: float | None = None
    piece_weight_g: float | None = None
    calories_kcal: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    total_fat_g: float | None = None
    saturated_fat_g: float | None = None
    total_sugar_g: float | None = None
    added_sugar_g: float | None = None
    fibre_g: float | None = None
    sodium_mg: float | None = None
    salt_g: float | None = None
    nutrition_source: str | None = None
    source_reference: str | None = None
    verification_status: str | None = Field(default=None, pattern="^(verified|estimated|pending_verification|insufficient_data)$")


class DishIngredientIn(BaseModel):
    ingredient_name: str = Field(..., min_length=1, max_length=160)
    ingredient_nutrition_id: str | None = None
    quantity: float = Field(..., gt=0, le=100000)
    unit: str = Field(default="g", max_length=24)
    custom_piece_weight_g: float | None = None
    notes: str = Field(default="", max_length=300)


class DishIngredientsSave(BaseModel):
    items: list[DishIngredientIn] = Field(default_factory=list)


class CalculateDishRequest(BaseModel):
    servings: float = Field(default=1.0, gt=0, le=100)
    serving_size_label: str = Field(default="1 serving", max_length=80)
    cooked_yield_grams: float | None = None
    uses_raw_values: bool = True
    force_overwrite_verified: bool = False


def _resolve_rest(db: Session, slug: str) -> Restaurant:
    rest = db.query(Restaurant).filter((Restaurant.slug == slug) | (Restaurant.id == slug)).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    return rest


# ---- Public Endpoints ----
@public_nutrition_router.get("/dishes/{dish_id}")
def get_public_dish_nutrition(
    dish_id: str,
    restaurant_slug: str = Query("mr-biriyaniwala"),
    db: Session = Depends(get_db),
):
    rest = _resolve_rest(db, restaurant_slug)
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == rest.id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    return serialize_dish_nutrition(db, dish)


@public_nutrition_router.get("/filter")
def filter_public_menu_by_nutrition(
    restaurant_slug: str = Query("mr-biriyaniwala"),
    protein: str = Query("any"),  # any | high | moderate | custom
    min_protein_g: float | None = Query(None),
    max_calories_kcal: float | None = Query(None),
    sugar: str = Query("any"),  # any | lower | custom
    max_sugar_g: float | None = Query(None),
    sodium: str = Query("any"),  # any | lower | custom
    max_sodium_mg: float | None = Query(None),
    is_veg: bool | None = Query(None),
    db: Session = Depends(get_db),
):
    rest = _resolve_rest(db, restaurant_slug)
    eff_min_protein = min_protein_g
    if protein == "high" and eff_min_protein is None:
        eff_min_protein = HIGH_PROTEIN_THRESHOLD_G
    elif protein == "moderate" and eff_min_protein is None:
        eff_min_protein = MODERATE_PROTEIN_THRESHOLD_G

    eff_max_sugar = max_sugar_g if sugar != "any" or max_sugar_g is not None else None
    if sugar == "lower" and eff_max_sugar is None:
        eff_max_sugar = LOWER_SUGAR_THRESHOLD_G

    eff_max_sodium = max_sodium_mg if sodium != "any" or max_sodium_mg is not None else None
    if sodium == "lower" and eff_max_sodium is None:
        eff_max_sodium = LOWER_SODIUM_THRESHOLD_MG

    items = filter_dishes_by_nutrition(
        db,
        rest.id,
        min_protein_g=eff_min_protein,
        max_calories_kcal=max_calories_kcal,
        max_sugar_g=eff_max_sugar,
        max_sodium_mg=eff_max_sodium,
        is_veg=is_veg,
    )
    return {
        "restaurant_id": rest.id,
        "count": len(items),
        "thresholds": {
            "high_protein_g": HIGH_PROTEIN_THRESHOLD_G,
            "moderate_protein_g": MODERATE_PROTEIN_THRESHOLD_G,
            "lower_sugar_g": LOWER_SUGAR_THRESHOLD_G,
            "lower_sodium_mg": LOWER_SODIUM_THRESHOLD_MG,
        },
        "items": items,
    }


@public_nutrition_router.post("/cart-summary")
def get_cart_nutrition_summary(payload: CartNutritionRequest, db: Session = Depends(get_db)):
    rest = _resolve_rest(db, payload.restaurant_slug)
    return calculate_cart_nutrition(db, rest.id, [it.model_dump() for it in payload.items])


@public_nutrition_router.post("/simulate")
def simulate_dish_nutrition(payload: SimulateNutritionRequest, db: Session = Depends(get_db)):
    rest = _resolve_rest(db, payload.restaurant_slug)
    dish = db.query(Dish).filter(Dish.id == payload.dish_id, Dish.restaurant_id == rest.id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    return simulate_hypothetical_modification(
        db,
        dish,
        remove_ingredients=payload.remove_ingredients,
        scale_ingredients=payload.scale_ingredients,
    )


# ---- Admin Endpoints ----
@admin_nutrition_router.get("/ingredients")
def list_admin_ingredients(
    q: str = Query(""),
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    seed_reference_ingredients(db)
    rows = (
        db.query(IngredientNutrition)
        .filter((IngredientNutrition.restaurant_id == user.restaurant_id) | (IngredientNutrition.restaurant_id.is_(None)))
        .order_by(IngredientNutrition.name.asc())
        .all()
    )
    if q.strip():
        needle = q.strip().lower()
        rows = [r for r in rows if needle in r.name.lower() or needle in r.category.lower()]
    return {
        "items": [
            {
                "id": r.id,
                "restaurant_id": r.restaurant_id,
                "name": r.name,
                "category": r.category,
                "density_g_per_ml": float(r.density_g_per_ml) if r.density_g_per_ml is not None else None,
                "piece_weight_g": float(r.piece_weight_g) if r.piece_weight_g is not None else None,
                "calories_kcal": float(r.calories_kcal) if r.calories_kcal is not None else None,
                "protein_g": float(r.protein_g) if r.protein_g is not None else None,
                "carbs_g": float(r.carbs_g) if r.carbs_g is not None else None,
                "total_fat_g": float(r.total_fat_g) if r.total_fat_g is not None else None,
                "total_sugar_g": float(r.total_sugar_g) if r.total_sugar_g is not None else None,
                "fibre_g": float(r.fibre_g) if r.fibre_g is not None else None,
                "sodium_mg": float(r.sodium_mg) if r.sodium_mg is not None else None,
                "nutrition_source": r.nutrition_source,
                "source_reference": r.source_reference,
                "verification_status": r.verification_status,
            }
            for r in rows
        ]
    }


@admin_nutrition_router.post("/ingredients")
def create_admin_ingredient(
    payload: IngredientCreate,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    from backend.services.nutrition_service import _dec, _norm
    row = IngredientNutrition(
        restaurant_id=user.restaurant_id,
        name=payload.name.strip(),
        normalized_name=_norm(payload.name),
        category=payload.category.strip(),
        density_g_per_ml=_dec(payload.density_g_per_ml),
        piece_weight_g=_dec(payload.piece_weight_g),
        tsp_g=_dec(payload.tsp_g),
        tbsp_g=_dec(payload.tbsp_g),
        cup_g=_dec(payload.cup_g),
        calories_kcal=_dec(payload.calories_kcal),
        protein_g=_dec(payload.protein_g),
        carbs_g=_dec(payload.carbs_g),
        total_fat_g=_dec(payload.total_fat_g),
        saturated_fat_g=_dec(payload.saturated_fat_g),
        total_sugar_g=_dec(payload.total_sugar_g),
        added_sugar_g=_dec(payload.added_sugar_g),
        fibre_g=_dec(payload.fibre_g),
        sodium_mg=_dec(payload.sodium_mg),
        salt_g=_dec(payload.salt_g),
        nutrition_source=payload.nutrition_source.strip(),
        source_reference=payload.source_reference.strip(),
        verification_status=payload.verification_status,
    )
    db.add(row)
    record_audit(db, restaurant_id=user.restaurant_id, admin_user=user, action="ingredient_nutrition.create", target_type="ingredient_nutrition", target_id=row.id, details={"name": row.name})
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "verification_status": row.verification_status}


@admin_nutrition_router.patch("/ingredients/{ing_id}")
def update_admin_ingredient(
    ing_id: str,
    payload: IngredientUpdate,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    from backend.services.nutrition_service import _dec, _norm
    row = db.query(IngredientNutrition).filter(IngredientNutrition.id == ing_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Ingredient not found.")
    if row.restaurant_id and row.restaurant_id != user.restaurant_id:
        raise HTTPException(status_code=403, detail="Cannot edit another restaurant's ingredient.")

    data = payload.model_dump(exclude_none=True)
    for k, v in data.items():
        if k in ("name", "category", "nutrition_source", "source_reference", "verification_status"):
            setattr(row, k, v.strip() if isinstance(v, str) else v)
            if k == "name":
                row.normalized_name = _norm(v)
        else:
            setattr(row, k, _dec(v))

    db.flush()
    recalculated = recalculate_dishes_for_ingredient(db, row.id, actor_id=user.id)
    record_audit(db, restaurant_id=user.restaurant_id, admin_user=user, action="ingredient_nutrition.update", target_type="ingredient_nutrition", target_id=row.id, details={"recalculated_dishes": recalculated})
    db.commit()
    return {"ok": True, "recalculated_dishes": recalculated}


@admin_nutrition_router.get("/dishes/{dish_id}")
def get_admin_dish_nutrition(
    dish_id: str,
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    ings = db.query(DishIngredient).filter(DishIngredient.dish_id == dish.id).all()
    hist = (
        db.query(NutritionCalculationHistory)
        .filter(NutritionCalculationHistory.dish_id == dish.id)
        .order_by(NutritionCalculationHistory.created_at.desc())
        .limit(10)
        .all()
    )
    return {
        "dish_id": dish.id,
        "dish_name": dish.name,
        "ingredients": [
            {
                "id": r.id,
                "ingredient_name": r.ingredient_name,
                "ingredient_nutrition_id": r.ingredient_nutrition_id,
                "quantity": float(r.quantity),
                "unit": r.unit,
                "custom_piece_weight_g": float(r.custom_piece_weight_g) if r.custom_piece_weight_g is not None else None,
                "resolved_grams": float(r.resolved_grams) if r.resolved_grams is not None else None,
                "notes": r.notes,
            }
            for r in ings
        ],
        "nutrition": serialize_dish_nutrition(db, dish),
        "history": [
            {"action": h.action, "source_version": h.source_version, "created_at": h.created_at.isoformat() if h.created_at else None}
            for h in hist
        ],
    }


@admin_nutrition_router.put("/dishes/{dish_id}/ingredients")
def save_admin_dish_ingredients(
    dish_id: str,
    payload: DishIngredientsSave,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    seed_reference_ingredients(db)
    db.query(DishIngredient).filter(DishIngredient.dish_id == dish.id).delete()
    db.flush()
    for it in payload.items:
        ref_id = it.ingredient_nutrition_id
        if not ref_id:
            ref = match_reference_ingredient(db, it.ingredient_name, user.restaurant_id)
            ref_id = ref.id if ref else None
        db.add(
            DishIngredient(
                restaurant_id=user.restaurant_id,
                dish_id=dish.id,
                ingredient_nutrition_id=ref_id,
                ingredient_name=it.ingredient_name.strip(),
                quantity=Decimal(str(it.quantity)),
                unit=it.unit.strip().lower(),
                custom_piece_weight_g=Decimal(str(it.custom_piece_weight_g)) if it.custom_piece_weight_g is not None else None,
                notes=it.notes.strip(),
            )
        )
    record_audit(db, restaurant_id=user.restaurant_id, admin_user=user, action="dish_ingredients.save", target_type="dish", target_id=dish.id, details={"count": len(payload.items)})
    db.commit()
    return {"ok": True, "count": len(payload.items)}


@admin_nutrition_router.post("/dishes/{dish_id}/calculate")
def calculate_admin_dish_nutrition(
    dish_id: str,
    payload: CalculateDishRequest,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    existing = db.query(DishNutrition).filter(DishNutrition.dish_id == dish.id).first()
    if existing and existing.verification_status == "verified" and not payload.force_overwrite_verified:
        raise HTTPException(
            status_code=409,
            detail="This dish's nutrition is manually verified. Pass force_overwrite_verified=true to recalculate and overwrite.",
        )
    calculate_dish_nutrition(
        db,
        dish,
        servings=payload.servings,
        serving_size_label=payload.serving_size_label,
        cooked_yield_grams=payload.cooked_yield_grams,
        uses_raw_values=payload.uses_raw_values,
        actor_id=user.id,
        action="calculate",
        force_overwrite_verified=payload.force_overwrite_verified,
    )
    return serialize_dish_nutrition(db, dish)


@admin_nutrition_router.post("/dishes/{dish_id}/verify")
def verify_admin_dish_nutrition(
    dish_id: str,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    dn = db.query(DishNutrition).filter(DishNutrition.dish_id == dish.id).first()
    if not dn or dn.completeness_status == "unavailable":
        raise HTTPException(status_code=400, detail="Calculate complete nutrition before marking verified.")
    dn.verification_status = "verified"
    dn.verified_by_admin_id = user.id
    dn.verified_at = datetime.now(timezone.utc)
    db.add(
        NutritionCalculationHistory(
            dish_id=dish.id,
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action="verify",
            source_version=dn.source_version,
            snapshot_json={"verification_status": "verified"},
        )
    )
    record_audit(db, restaurant_id=user.restaurant_id, admin_user=user, action="dish_nutrition.verify", target_type="dish", target_id=dish.id, details={})
    db.commit()
    return serialize_dish_nutrition(db, dish)


@admin_nutrition_router.get("/audit-report")
def get_admin_nutrition_audit(
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    from backend.services.nutrition_service import get_nutrition_audit_report
    return get_nutrition_audit_report(db, user.restaurant_id)


@admin_nutrition_router.post("/export-csvs")
def export_admin_nutrition_csvs(
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    from backend.services.nutrition_service import export_nutrition_csvs
    return export_nutrition_csvs(db, user.restaurant_id)


@admin_nutrition_router.post("/import-csvs")
def import_admin_nutrition_csvs(
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    from backend.services.nutrition_service import import_nutrition_csvs
    return import_nutrition_csvs(db, user.restaurant_id, actor_id=user.id)
