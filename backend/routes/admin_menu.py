from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from backend.audit import record_audit
from backend.auth import require_permissions
from backend.config import settings
from backend.database import get_db
from backend.models import AdminUser, Category, Dish, DishEvidence, DishReview, OrderItem
from backend.services.knowledge_builder import build_completeness_report, enrich_and_sync_knowledge, normalize_nutrition_info
from backend.services.rag_service import invalidate_rag_cache, sync_live_restaurant_chunks
from backend.schemas import (
    AvailabilityPatch,
    CategoryCreate,
    CategoryReorderRequest,
    CategoryUpdate,
    DishCreate,
    DishUpdate,
)

router = APIRouter(prefix="/api/v1/admin", tags=["Admin Menu & Categories"])


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or f"item-{uuid.uuid4().hex[:6]}"


def _serialize_dish(dish: Dish, cat_name: str, reviews: list[DishReview], order_count: int) -> dict:
    approved = [r.overall_rating for r in reviews if r.moderation_status == "approved"]
    return {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "category_id": dish.category_id,
        "category_name": cat_name,
        "name": dish.name,
        "short_desc": dish.short_desc,
        "detailed_desc": dish.detailed_desc,
        "price": float(dish.price),
        "image_url": dish.image_url,
        "hero_clip_slug": dish.hero_clip_slug,
        "is_veg": dish.is_veg,
        "is_available": dish.is_available,
        "unavailable_until": dish.unavailable_until.isoformat() if dish.unavailable_until else None,
        "unavailable_reason": dish.unavailable_reason,
        "is_featured": dish.is_featured,
        "is_archived": dish.is_archived,
        "spice_level": dish.spice_level,
        "prep_time": dish.prep_time,
        "prep_method": dish.prep_method,
        "ingredients": dish.ingredients or [],
        "allergens": dish.allergens or [],
        "dietary_suitability": dish.dietary_suitability or [],
        "nutrition_info": (dish.knowledge_meta or {}).get("nutrition_info"),
        "average_rating": round(sum(approved) / len(approved), 1) if approved else 0.0,
        "review_count": len(reviews),
        "historical_order_count": order_count,
        "updated_at": dish.updated_at.isoformat() if dish.updated_at else None,
    }


@router.post("/uploads/image")
async def upload_admin_image(
    file: UploadFile = File(...),
    user: AdminUser = Depends(require_permissions("menu.availability")),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise HTTPException(status_code=400, detail="Only .webp, .jpg, .jpeg, or .png images are allowed.")
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image exceeds 5MB maximum size.")
    fname = f"img_{uuid.uuid4().hex[:12]}{ext}"
    (settings.UPLOAD_DIR / fname).write_bytes(raw)
    return {"url": f"/uploads/{fname}", "filename": fname}


# ---------------------------------------------------------------------------
# Dishes CRUD + Availability
# ---------------------------------------------------------------------------
@router.get("/dishes")
def list_admin_dishes(
    q: str = "",
    category_id: str = "",
    diet: str = Query("all", pattern="^(all|veg|nonveg)$"),
    availability: str = Query("all", pattern="^(all|available|unavailable)$"),
    include_archived: bool = False,
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    rid = user.restaurant_id
    cats = {c.id: c.name for c in db.query(Category).filter(Category.restaurant_id == rid).all()}
    query = db.query(Dish).filter(Dish.restaurant_id == rid)
    if not include_archived:
        query = query.filter(Dish.is_archived.is_(False))
    if category_id:
        query = query.filter(Dish.category_id == category_id)
    if diet == "veg":
        query = query.filter(Dish.is_veg.is_(True))
    elif diet == "nonveg":
        query = query.filter(Dish.is_veg.is_(False))
    if availability == "available":
        query = query.filter(Dish.is_available.is_(True))
    elif availability == "unavailable":
        query = query.filter(Dish.is_available.is_(False))

    dishes = query.order_by(Dish.sort_order.asc(), Dish.created_at.asc()).all()
    if q.strip():
        needle = q.strip().lower()
        dishes = [
            d
            for d in dishes
            if needle in d.name.lower() or needle in (d.short_desc or "").lower() or any(needle in i.lower() for i in (d.ingredients or []))
        ]

    reviews = db.query(DishReview).filter(DishReview.restaurant_id == rid).all()
    revs_map: dict[str, list[DishReview]] = {}
    for r in reviews:
        revs_map.setdefault(r.dish_id, []).append(r)

    oi_counts: dict[str, int] = {}
    for row in db.query(OrderItem.dish_id).filter(OrderItem.dish_id.isnot(None)).all():
        oi_counts[row[0]] = oi_counts.get(row[0], 0) + 1

    return {
        "items": [_serialize_dish(d, cats.get(d.category_id, "Uncategorized"), revs_map.get(d.id, []), oi_counts.get(d.id, 0)) for d in dishes]
    }


@router.get("/dishes/{dish_id}")
def get_admin_dish(
    dish_id: str,
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    cat = db.query(Category).filter(Category.id == dish.category_id).first()
    revs = db.query(DishReview).filter(DishReview.dish_id == dish.id).all()
    order_count = db.query(OrderItem).filter(OrderItem.dish_id == dish.id).count()
    return _serialize_dish(dish, cat.name if cat else "Uncategorized", revs, order_count)


@router.post("/dishes", status_code=201)
def create_admin_dish(
    payload: DishCreate,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    cat = db.query(Category).filter(Category.id == payload.category_id, Category.restaurant_id == user.restaurant_id, Category.is_archived.is_(False)).first()
    if not cat:
        raise HTTPException(status_code=400, detail="Valid active category is required.")

    base_slug = _slugify(payload.name)
    dish_id = base_slug
    if db.query(Dish).filter(Dish.id == dish_id).first():
        dish_id = f"{base_slug}-{uuid.uuid4().hex[:5]}"

    dish = Dish(
        id=dish_id,
        restaurant_id=user.restaurant_id,
        category_id=cat.id,
        name=payload.name.strip(),
        short_desc=payload.short_desc.strip(),
        detailed_desc=(payload.detailed_desc or payload.short_desc).strip(),
        price=payload.price,
        image_url=payload.image_url.strip() or "media/img/handi-dum.webp",
        hero_clip_slug=payload.hero_clip_slug,
        is_veg=payload.is_veg,
        is_available=payload.is_available,
        unavailable_until=payload.unavailable_until,
        unavailable_reason=payload.unavailable_reason.strip(),
        is_featured=payload.is_featured,
        spice_level=payload.spice_level.strip(),
        prep_time=payload.prep_time.strip(),
        prep_method=payload.prep_method.strip(),
        ingredients=payload.ingredients,
        allergens=payload.allergens,
        dietary_suitability=payload.dietary_suitability or (["Vegetarian"] if payload.is_veg else ["Non-Vegetarian"]),
        knowledge_meta=(
            {
                "nutrition_info": normalize_nutrition_info(
                    {
                        "calories_kcal": payload.nutrition_info.calories_kcal,
                        "protein_g": payload.nutrition_info.protein_g,
                        "sugar_g": payload.nutrition_info.sugar_g,
                        "salt_g": payload.nutrition_info.salt_g,
                        "serving_size": payload.nutrition_info.serving_size,
                        "source": "admin_entered",
                        "verification_status": "restaurant_reported_unverified",
                    }
                )
            }
            if payload.nutrition_info is not None
            else {}
        ),
    )
    db.add(dish)
    db.flush()
    enrich_and_sync_knowledge(db, user.restaurant_id)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="dish_created",
        target_type="dish",
        target_id=dish.id,
        details={"name": dish.name, "price": float(dish.price), "category": cat.name},
    )
    db.commit()
    enrich_and_sync_knowledge(db, user.restaurant_id)
    invalidate_rag_cache(user.restaurant_id)
    db.refresh(dish)
    return _serialize_dish(dish, cat.name, [], 0)


@router.put("/dishes/{dish_id}")
def update_admin_dish(
    dish_id: str,
    payload: DishUpdate,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")

    old_price = dish.price
    old_avail = dish.is_available
    updates = payload.model_dump(exclude_unset=True)

    if "category_id" in updates:
        cat = db.query(Category).filter(Category.id == updates["category_id"], Category.restaurant_id == user.restaurant_id, Category.is_archived.is_(False)).first()
        if not cat:
            raise HTTPException(status_code=400, detail="Target category does not exist.")

    nutrition_provided = "nutrition_info" in payload.model_fields_set
    raw_nutrition = updates.pop("nutrition_info", None)

    for field, value in updates.items():
        setattr(dish, field, value)

    if nutrition_provided:
        km = dict(dish.knowledge_meta or {})
        if raw_nutrition is None:
            km["nutrition_info"] = None
        else:
            km["nutrition_info"] = normalize_nutrition_info(
                {
                    "calories_kcal": raw_nutrition.get("calories_kcal"),
                    "protein_g": raw_nutrition.get("protein_g"),
                    "sugar_g": raw_nutrition.get("sugar_g"),
                    "salt_g": raw_nutrition.get("salt_g"),
                    "serving_size": raw_nutrition.get("serving_size"),
                    "source": "admin_entered",
                    "verification_status": "restaurant_reported_unverified",
                }
            )
        dish.knowledge_meta = km

    if "price" in updates and old_price != dish.price:
        record_audit(
            db,
            restaurant_id=user.restaurant_id,
            admin_user=user,
            action="price_changed",
            target_type="dish",
            target_id=dish.id,
            details={"old_price": float(old_price), "new_price": float(dish.price)},
        )
    if "is_available" in updates and old_avail != dish.is_available:
        record_audit(
            db,
            restaurant_id=user.restaurant_id,
            admin_user=user,
            action="availability_changed",
            target_type="dish",
            target_id=dish.id,
            details={"is_available": dish.is_available},
        )
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="dish_edited",
        target_type="dish",
        target_id=dish.id,
        details={"fields": sorted(updates.keys())},
    )
    db.commit()
    enrich_and_sync_knowledge(db, user.restaurant_id)
    invalidate_rag_cache(user.restaurant_id)
    db.refresh(dish)
    cat = db.query(Category).filter(Category.id == dish.category_id).first()
    revs = db.query(DishReview).filter(DishReview.dish_id == dish.id).all()
    order_count = db.query(OrderItem).filter(OrderItem.dish_id == dish.id).count()
    return _serialize_dish(dish, cat.name if cat else "Uncategorized", revs, order_count)


@router.patch("/dishes/{dish_id}/availability")
def toggle_dish_availability(
    dish_id: str,
    payload: AvailabilityPatch,
    user: AdminUser = Depends(require_permissions("menu.availability")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id, Dish.is_archived.is_(False)).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")

    dish.is_available = payload.is_available
    dish.unavailable_until = None if payload.is_available else payload.unavailable_until
    dish.unavailable_reason = "" if payload.is_available else payload.unavailable_reason.strip()
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="availability_changed",
        target_type="dish",
        target_id=dish.id,
        details={
            "name": dish.name,
            "is_available": dish.is_available,
            "unavailable_until": dish.unavailable_until.isoformat() if dish.unavailable_until else None,
        },
    )
    db.commit()
    enrich_and_sync_knowledge(db, user.restaurant_id)
    invalidate_rag_cache(user.restaurant_id)
    return {"id": dish.id, "is_available": dish.is_available, "unavailable_until": dish.unavailable_until.isoformat() if dish.unavailable_until else None}


@router.delete("/dishes/{dish_id}")
def delete_admin_dish(
    dish_id: str,
    force_archive: bool = True,
    user: AdminUser = Depends(require_permissions("menu.delete")),
    db: Session = Depends(get_db),
):
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.restaurant_id == user.restaurant_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")

    has_history = db.query(OrderItem).filter(OrderItem.dish_id == dish.id).first() is not None
    if has_history or force_archive:
        dish.is_archived = True
        dish.is_available = False
        record_audit(
            db,
            restaurant_id=user.restaurant_id,
            admin_user=user,
            action="dish_archived",
            target_type="dish",
            target_id=dish.id,
            details={"name": dish.name, "preserved_historical_orders": has_history},
        )
        db.commit()
        invalidate_rag_cache(user.restaurant_id)
        return {"id": dish.id, "mode": "archived", "preserved_historical_orders": has_history}

    name = dish.name
    db.delete(dish)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="dish_deleted",
        target_type="dish",
        target_id=dish_id,
        details={"name": name},
    )
    db.commit()
    enrich_and_sync_knowledge(db, user.restaurant_id)
    invalidate_rag_cache(user.restaurant_id)
    return {"id": dish_id, "mode": "deleted"}


# ---------------------------------------------------------------------------
# Categories CRUD & Reordering
# ---------------------------------------------------------------------------
@router.get("/categories")
def list_admin_categories(
    include_archived: bool = False,
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    q = db.query(Category).filter(Category.restaurant_id == user.restaurant_id)
    if not include_archived:
        q = q.filter(Category.is_archived.is_(False))
    cats = q.order_by(Category.sort_order.asc(), Category.created_at.asc()).all()
    dishes = db.query(Dish).filter(Dish.restaurant_id == user.restaurant_id, Dish.is_archived.is_(False)).all()
    count_map: dict[str, int] = {}
    for d in dishes:
        count_map[d.category_id] = count_map.get(d.category_id, 0) + 1
    return {
        "items": [
            {
                "id": c.id,
                "name": c.name,
                "slug": c.slug,
                "description": c.description,
                "image_url": c.image_url,
                "sort_order": c.sort_order,
                "is_active": c.is_active,
                "is_archived": c.is_archived,
                "dish_count": count_map.get(c.id, 0),
            }
            for c in cats
        ]
    }


@router.post("/categories", status_code=201)
def create_admin_category(
    payload: CategoryCreate,
    user: AdminUser = Depends(require_permissions("categories.write")),
    db: Session = Depends(get_db),
):
    slug = _slugify(payload.slug or payload.name)
    exists = db.query(Category).filter(Category.restaurant_id == user.restaurant_id, Category.slug == slug).first()
    if exists:
        slug = f"{slug}-{uuid.uuid4().hex[:4]}"
    cat = Category(
        restaurant_id=user.restaurant_id,
        name=payload.name.strip(),
        slug=slug,
        description=payload.description.strip(),
        image_url=payload.image_url.strip(),
        sort_order=payload.sort_order,
        is_active=payload.is_active,
    )
    db.add(cat)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="category_created",
        target_type="category",
        target_id=cat.id,
        details={"name": cat.name},
    )
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "slug": cat.slug, "sort_order": cat.sort_order, "is_active": cat.is_active}


@router.put("/categories/{cat_id}")
def update_admin_category(
    cat_id: str,
    payload: CategoryUpdate,
    user: AdminUser = Depends(require_permissions("categories.write")),
    db: Session = Depends(get_db),
):
    cat = db.query(Category).filter(Category.id == cat_id, Category.restaurant_id == user.restaurant_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(cat, k, v)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="category_updated",
        target_type="category",
        target_id=cat.id,
        details={"fields": sorted(updates.keys()), "name": cat.name},
    )
    db.commit()
    return {"id": cat.id, "name": cat.name, "is_active": cat.is_active, "sort_order": cat.sort_order}


@router.post("/categories/reorder")
def reorder_categories(
    payload: CategoryReorderRequest,
    user: AdminUser = Depends(require_permissions("categories.write")),
    db: Session = Depends(get_db),
):
    cats = db.query(Category).filter(Category.restaurant_id == user.restaurant_id).all()
    cat_map = {c.id: c for c in cats}
    for idx, cid in enumerate(payload.ordered_ids):
        if cid in cat_map:
            cat_map[cid].sort_order = idx
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="categories_reordered",
        target_type="category",
        target_id=",".join(payload.ordered_ids[:6]),
        details={"count": len(payload.ordered_ids)},
    )
    db.commit()
    return {"ok": True}


@router.delete("/categories/{cat_id}")
def delete_admin_category(
    cat_id: str,
    reassign_to: str | None = None,
    user: AdminUser = Depends(require_permissions("categories.write")),
    db: Session = Depends(get_db),
):
    cat = db.query(Category).filter(Category.id == cat_id, Category.restaurant_id == user.restaurant_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")

    active_dishes = db.query(Dish).filter(Dish.category_id == cat.id, Dish.is_archived.is_(False)).all()
    if active_dishes:
        if reassign_to and reassign_to != cat.id:
            target = db.query(Category).filter(Category.id == reassign_to, Category.restaurant_id == user.restaurant_id, Category.is_archived.is_(False)).first()
            if not target:
                raise HTTPException(status_code=400, detail="Reassignment target category not found.")
            for d in active_dishes:
                d.category_id = target.id
        else:
            raise HTTPException(
                status_code=409,
                detail=f"Category '{cat.name}' still contains {len(active_dishes)} active dish(es). Reassign or archive them before deleting.",
            )

    cat.is_archived = True
    cat.is_active = False
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="category_archived",
        target_type="category",
        target_id=cat.id,
        details={"name": cat.name, "reassigned_to": reassign_to},
    )
    db.commit()
    return {"ok": True, "archived_id": cat.id}


# ---------------------------------------------------------------------------
# Knowledge Base Completeness, Evidence Management & Re-Indexing
# ---------------------------------------------------------------------------
@router.get("/knowledge/completeness")
def get_knowledge_completeness(
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    return build_completeness_report(db, restaurant_id=user.restaurant_id)


@router.post("/knowledge/reindex")
def reindex_knowledge_base(
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    stats = enrich_and_sync_knowledge(db, restaurant_id=user.restaurant_id)
    invalidate_rag_cache(user.restaurant_id)
    vectors = sync_live_restaurant_chunks(db, user.restaurant_id, force=True)
    report = build_completeness_report(db, restaurant_id=user.restaurant_id)
    return {"stats": stats, "vectors_synced": vectors, "report": report}


@router.get("/knowledge/evidence")
def list_knowledge_evidence(
    dish_id: str | None = Query(default=None),
    evidence_category: str | None = Query(default=None),
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    q = db.query(DishEvidence).filter(DishEvidence.restaurant_id == user.restaurant_id)
    if dish_id:
        q = q.filter(DishEvidence.dish_id == dish_id)
    if evidence_category:
        q = q.filter(DishEvidence.evidence_category == evidence_category)
    rows = q.order_by(DishEvidence.dish_name.asc(), DishEvidence.evidence_category.asc()).limit(250).all()
    return [
        {
            "id": r.id,
            "dish_id": r.dish_id,
            "dish_name": r.dish_name,
            "evidence_category": r.evidence_category,
            "content": r.content,
            "source_type": r.source_type,
            "source_reference": r.source_reference,
            "verification_status": r.verification_status,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    ]


@router.put("/knowledge/evidence/{evidence_id}")
def update_knowledge_evidence(
    evidence_id: str,
    payload: dict,
    user: AdminUser = Depends(require_permissions("menu.write")),
    db: Session = Depends(get_db),
):
    ev = db.query(DishEvidence).filter(DishEvidence.id == evidence_id, DishEvidence.restaurant_id == user.restaurant_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Evidence record not found.")
    if "content" in payload and str(payload["content"]).strip():
        ev.content = str(payload["content"]).strip()
    if "verification_status" in payload and payload["verification_status"] in (
        "verified_restaurant", "publicly_sourced", "synthetic_demonstration", "unknown"
    ):
        ev.verification_status = payload["verification_status"]
    db.commit()
    enrich_and_sync_knowledge(db, user.restaurant_id)
    invalidate_rag_cache(user.restaurant_id)
    return {"id": ev.id, "verification_status": ev.verification_status, "content": ev.content}
