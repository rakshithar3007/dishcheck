from __future__ import annotations

from typing import Any
from sqlalchemy.orm import Session

from backend.models import Dish, DishReview, Restaurant
from backend.services.rag_service import (
    COLLECTION_NAME,
    _build_dish_feedback,
    _dish_to_structured_card,
    _embed_texts,
    _load_restaurant_snapshot,
    _match_dish_in_question,
    _query_collection_hits,
    _tokenize,
    get_collection,
    sync_live_restaurant_chunks,
)

ALL_TOOL_NAMES = (
    "menu_search",
    "dish_details",
    "rag_evidence",
    "review_analysis",
    "dietary_allergen",
    "dish_availability",
)


def resolve_snapshot(db: Session, restaurant_id_or_slug: str) -> dict[str, Any] | None:
    """Reuse existing RAG snapshot loader with strict restaurant isolation."""
    return _load_restaurant_snapshot(db, restaurant_id_or_slug)


_NON_VEG_INGREDIENT_TERMS = (
    "chicken", "mutton", "lamb", "goat", "beef", "pork", "fish",
    "prawn", "shrimp", "seafood", "meat", "broth", "stock", "gelatin",
    "egg", "eggs",
)


def _is_verified_vegetarian_dish(d: Dish) -> bool:
    """Strict vegetarian check: verified classification + non-empty safe ingredients."""
    dc = (getattr(d, "dietary_classification", None) or "unknown").lower()
    if dc not in ("vegetarian", "vegan") or not d.is_veg:
        return False
    ingredients = list(d.ingredients or [])
    if not ingredients:
        return False
    blob = " ".join(ingredients + list(d.allergens or []) + [d.prep_method or ""]).lower()
    if any(term in blob for term in _NON_VEG_INGREDIENT_TERMS):
        return False
    return True


def _matches_cuisines(cat_lower: str, hay: str, cuisines: list[str]) -> bool:
    clean = [c.strip().lower() for c in cuisines if c and c.strip() and c.strip().lower() not in ("no preference", "no_preference", "any")]
    if not clean:
        return True
    for c in clean:
        if c == "north indian" and any(k in cat_lower or k in hay for k in ("biryani", "starter", "main course", "bread", "naan", "paneer", "dal", "tandoor", "makhani", "rogan", "kulcha")):
            return True
        if c == "south indian" and any(k in cat_lower or k in hay for k in ("south indian", "dosa", "idli", "vada", "sambar", "malabar", "guntur", "hyderabadi")):
            return True
        if c in ("chinese", "indo-chinese") and any(k in cat_lower or k in hay for k in ("indo-chinese", "rice & noodles", "hakka", "manchurian", "chilli paneer", "fried rice")):
            return True
        if c in cat_lower or c in hay:
            return True
    return False


def _matches_meal_pref(cat_lower: str, hay: str, meal_pref: str | None) -> bool:
    if not meal_pref:
        return True
    mt = meal_pref.strip().lower().replace(" ", "_")
    if mt in ("no_preference", "no preference", ""):
        return True
    if mt == "breakfast":
        return any(k in cat_lower or k in hay for k in ("south indian", "dosa", "idli", "vada", "paratha", "roti", "bread"))
    if mt in ("lunch", "dinner", "full_meal", "filling"):
        return any(k in cat_lower for k in ("biryani", "main", "rice", "south indian", "seafood"))
    if mt in ("snacks", "starters", "light"):
        return any(k in cat_lower for k in ("starter", "indo-chinese", "bread", "dessert", "beverage"))
    if mt in ("desserts", "dessert"):
        return "dessert" in cat_lower
    return mt in cat_lower or mt in hay


def menu_search_tool(
    db: Session,
    snap: dict[str, Any],
    query: str = "",
    is_veg: bool | None = None,
    strict_dietary_filter: bool = False,
    dietary_preference: str | None = None,
    spice_max: str | None = None,
    budget_min: float | None = None,
    budget_max: float | None = None,
    meal_type: str | None = None,
    cuisine: str | None = None,
    cuisines: list[str] | None = None,
    taste_preferences: list[str] | None = None,
    avoid_ingredients: list[str] | None = None,
    disliked_foods: list[str] | None = None,
    favourite_dishes: list[str] | None = None,
    available_only: bool = True,
) -> dict[str, Any]:
    """Tool 1: Search dishes in the active restaurant only."""
    rest: Restaurant = snap["rest"]
    cat_map: dict[str, str] = snap["cat_map"]
    dishes: list[Dish] = snap["dishes"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]

    not_spicy_set = {"mild"}
    mild_set = {"mild", "mild-medium"}
    med_set = {"mild", "mild-medium", "medium"}
    spicy_set = {"medium", "medium-hot", "hot"}
    very_spicy_set = {"medium-hot", "hot"}
    avoid_lower = [a.strip().lower() for a in (avoid_ingredients or []) if a and a.strip()]
    dislike_lower = [x.strip().lower() for x in (disliked_foods or []) if x and x.strip()]
    fav_lower = [x.strip().lower() for x in (favourite_dishes or []) if x and x.strip()]
    taste_lower = [t.strip().lower() for t in (taste_preferences or []) if t and t.strip() and "no preference" not in t.lower()]
    q_tokens = _tokenize(query)
    wants_strict_veg = bool(is_veg is True or dietary_preference in ("vegetarian", "vegan") or (strict_dietary_filter and is_veg is True))

    matched: list[tuple[float, Dish]] = []
    for d in dishes:
        if available_only and not d.is_available:
            continue
        if wants_strict_veg:
            if not _is_verified_vegetarian_dish(d):
                continue
        elif is_veg is False and d.is_veg:
            continue

        price_val = float(d.price)
        if budget_min is not None and price_val < float(budget_min):
            continue
        if budget_max is not None and price_val > float(budget_max):
            continue

        sl = (d.spice_level or "").lower()
        sp = (spice_max or "").lower().replace(" ", "_")
        if sp == "not_spicy" and sl not in not_spicy_set:
            continue
        if sp == "mild" and sl not in mild_set:
            continue
        if sp == "medium" and sl not in med_set:
            continue
        if sp == "spicy" and sl not in spicy_set:
            continue
        if sp == "very_spicy" and sl not in very_spicy_set:
            continue

        cat_name = cat_map.get(d.category_id, "")
        cat_lower = cat_name.lower()
        hay = f"{d.name} {cat_name} {d.short_desc} {d.detailed_desc} {' '.join(d.ingredients or [])}".lower()

        if not _matches_meal_pref(cat_lower, hay, meal_type):
            continue
        if cuisines and not _matches_cuisines(cat_lower, hay, cuisines):
            continue
        if cuisine and cuisine.lower() not in hay:
            continue

        ing_all_blob = f"{d.name} {' '.join(d.ingredients or [])} {' '.join(d.allergens or [])}".lower()
        if avoid_lower and any(av in ing_all_blob for av in avoid_lower):
            continue
        if dislike_lower and any(dl in ing_all_blob for dl in dislike_lower):
            continue

        score = float(sum(1 for tok in q_tokens if tok in hay))
        if d.is_featured:
            score += 0.5
        if taste_lower:
            score += sum(1.0 for t in taste_lower if t.replace("_", " ") in hay)
        if fav_lower:
            score += sum(2.0 for fv in fav_lower if fv in hay)
        revs = reviews_by_dish.get(d.id, [])
        if revs:
            nums = [r.overall_rating for r in revs if r.overall_rating is not None]
            if nums:
                score += (sum(nums) / len(nums)) * 0.25
        matched.append((score, d))

    matched.sort(key=lambda item: (-item[0], item[1].sort_order))
    selected = [d for _, d in matched]

    cards = [
        _dish_to_structured_card(
            d,
            cat_map.get(d.category_id, "Menu"),
            rest.currency_symbol,
            reviews_by_dish.get(d.id, []),
            include_feedback=False,
        )
        for d in selected
    ]
    return {"tool": "menu_search", "restaurant_id": rest.id, "count": len(cards), "dishes": cards}


def dish_details_tool(
    db: Session,
    snap: dict[str, Any],
    dish_id: str | None = None,
    question: str = "",
) -> dict[str, Any]:
    """Tool 2: Retrieve exact PostgreSQL details for a target dish in the active restaurant."""
    rest: Restaurant = snap["rest"]
    cat_map: dict[str, str] = snap["cat_map"]
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]

    target = _match_dish_in_question(question, dishes) if question else None
    if target is None and dish_id and dish_id in dish_map:
        target = dish_map[dish_id]

    if not target:
        return {"tool": "dish_details", "found": False, "dish": None}

    card = _dish_to_structured_card(
        target,
        cat_map.get(target.category_id, "Menu"),
        rest.currency_symbol,
        reviews_by_dish.get(target.id, []),
        include_feedback=False,
    )
    return {"tool": "dish_details", "found": True, "dish": card}


def rag_evidence_retrieval_tool(
    db: Session,
    snap: dict[str, Any],
    question: str,
    dish_id: str | None = None,
    eligible_dish_ids: list[str] | None = None,
    strict_vegetarian: bool = False,
    q_vec: list[float] | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Tool 3: Query the existing ChromaDB collection (strict restaurant_id + dietary isolation)."""
    rest: Restaurant = snap["rest"]
    try:
        from backend.services.rag_service import _chroma_lock, _embed_lock
        if not _chroma_lock.acquire(timeout=3.0):
            return {"tool": "rag_evidence", "collection": COLLECTION_NAME, "count": 0, "matches": [], "notice": "warm_up_in_progress"}
        try:
            collection, _, _ = get_collection()
            if collection.count() == 0:
                sync_live_restaurant_chunks(db, rest.id, snapshot=snap)
            if q_vec is not None:
                vec = q_vec
            else:
                if not _embed_lock.acquire(timeout=3.0):
                    return {"tool": "rag_evidence", "collection": COLLECTION_NAME, "count": 0, "matches": [], "notice": "warm_up_in_progress"}
                try:
                    vec = _embed_texts([question])[0]
                finally:
                    _embed_lock.release()
            filters: list[dict[str, Any]] = [{"restaurant_id": rest.id}]
            if dish_id:
                filters.append({"dish_id": dish_id})
            if strict_vegetarian:
                filters.append({"is_veg": True})
            where: dict[str, Any] = {"$and": filters} if len(filters) > 1 else filters[0]
            hits = _query_collection_hits(
                db, rest.id, collection, vec, where, n_results=top_k, question_text=question
            )
        finally:
            _chroma_lock.release()
        if eligible_dish_ids is not None:
            allowed = set(eligible_dish_ids)
            hits = [h for h in hits if (h.get("metadata") or {}).get("dish_id") in allowed]
        return {
            "tool": "rag_evidence",
            "collection": COLLECTION_NAME,
            "count": len(hits),
            "matches": hits,
        }
    except Exception as exc:
        return {
            "tool": "rag_evidence",
            "collection": COLLECTION_NAME,
            "count": 0,
            "matches": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def customer_review_analysis_tool(
    db: Session,
    snap: dict[str, Any],
    dish_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Tool 4: Summarize approved customer reviews from PostgreSQL without fabricating feedback."""
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    reviews_by_dish: dict[str, list[DishReview]] = snap["reviews_by_dish"]

    targets: list[Dish] = []
    if dish_ids:
        targets = [dish_map[did] for did in dish_ids if did in dish_map]
    else:
        targets = [d for d in dishes if reviews_by_dish.get(d.id)]

    analyses: dict[str, dict[str, Any]] = {}
    for d in targets:
        analyses[d.id] = _build_dish_feedback(reviews_by_dish.get(d.id, []))

    return {"tool": "review_analysis", "dish_feedback": analyses}


def dietary_allergen_verification_tool(
    db: Session,
    snap: dict[str, Any],
    dish_ids: list[str] | None = None,
    question: str = "",
) -> dict[str, Any]:
    """Tool 5: Verify dietary suitability, ingredients, and allergen uncertainty."""
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    targets = [dish_map[did] for did in dish_ids if did in dish_map] if dish_ids else dishes

    q_lower = question.lower()
    asked_allergens: list[str] = []
    for key, terms in (
        ("dairy", ("dairy", "milk", "paneer", "ghee", "butter", "yoghurt", "cream")),
        ("nuts", ("nut", "nuts", "peanut", "peanuts", "cashew", "almond", "pistachio")),
        ("gluten", ("gluten", "wheat")),
        ("shellfish", ("shellfish", "prawn")),
    ):
        if any(t in q_lower for t in terms):
            asked_allergens.append(key)

    checks: list[dict[str, Any]] = []
    for d in targets:
        allergens = list(d.allergens or [])
        ingredients = list(d.ingredients or [])
        blob = " ".join(allergens + ingredients).lower()
        confirmed_hits = [k for k in asked_allergens if k in blob or (k == "nuts" and any(n in blob for n in ("cashew", "almond", "pistachio", "peanut")))]
        uncertain = bool(asked_allergens) and not confirmed_hits
        checks.append(
            {
                "dish_id": d.id,
                "dish_name": d.name,
                "is_veg": bool(d.is_veg),
                "dietary_suitability": list(d.dietary_suitability or []),
                "ingredients": ingredients,
                "confirmed_allergens": allergens,
                "matched_query_allergens": confirmed_hits,
                "uncertain_for_asked_allergen": uncertain,
                "staff_notice": "Please confirm severe allergies or cross-contact risk with restaurant staff.",
            }
        )

    return {"tool": "dietary_allergen", "asked_allergens": asked_allergens, "checks": checks}


def dish_availability_tool(
    db: Session,
    snap: dict[str, Any],
    dish_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Tool 6: Verify live orderable availability from PostgreSQL."""
    dishes: list[Dish] = snap["dishes"]
    dish_map: dict[str, Dish] = snap["dish_map"]
    targets = [dish_map[did] for did in dish_ids if did in dish_map] if dish_ids else dishes

    statuses = {
        d.id: {
            "dish_name": d.name,
            "is_available": bool(d.is_available),
            "unavailable_reason": d.unavailable_reason or "",
        }
        for d in targets
    }
    return {"tool": "dish_availability", "availability": statuses}
