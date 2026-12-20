from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from backend.models import Category, Dish, DishEvidence, DishReview, Restaurant

EVIDENCE_CATEGORIES = (
    "general_description",
    "ingredients",
    "taste_flavour",
    "spice_profile",
    "preparation",
    "dietary_suitability",
    "allergen_info",
    "portion_size",
    "nutrition_info",
    "customer_reviews",
    "faq",
)

_ALT_NAMES: dict[str, list[str]] = {
    "hyderabadi-chicken-dum-biryani": ["Chicken Dum Biryani", "Kacchi Chicken Biryani", "Chicken Biryani"],
    "nizami-goat-dum-biryani": ["Mutton Dum Biryani", "Goat Biryani", "Mutton Biryani"],
    "subz-handi-dum-biryani": ["Veg Biryani", "Vegetable Dum Biryani", "Subz Biryani"],
    "ajwain-paneer-tikka": ["Paneer Tikka", "Charred Paneer Tikka"],
    "old-delhi-butter-chicken": ["Butter Chicken", "Murgh Makhani"],
    "overnight-dal-makhani": ["Dal Makhani", "Black Dal"],
    "kadai-paneer-capsicum": ["Kadai Paneer", "Karahi Paneer"],
    "blistered-garlic-naan": ["Garlic Naan", "Butter Garlic Naan"],
    "flaky-malabar-parotta": ["Laccha Paratha", "Malabar Parotta"],
    "masala-dosa-classic": ["Masala Dosa", "Mysore Masala Dosa", "Dosa"],
    "paneer-butter-masala": ["Paneer Makhani", "Butter Paneer"],
    "palak-paneer-lahsuni": ["Palak Paneer", "Spinach Paneer"],
    "hot-gulab-jamun": ["Gulab Jamun"],
    "belgian-chocolate-brownie": ["Chocolate Brownie", "Dark Chocolate Brownie"],
    "veg-hakka-noodles": ["Hakka Noodles", "Veg Noodles"],
}

_CUISINE_BY_CAT = {
    "Biryani": "Hyderabadi Dum",
    "Starters": "North Indian Charcoal Tandoor",
    "Main Course": "North Indian Mughlai",
    "Breads & Naan": "North Indian Tandoor Breads",
    "South Indian": "South Indian Tiffin & Coastal",
    "Indo-Chinese": "Indo-Chinese Wok",
    "Rice & Noodles": "Indo-Chinese & Pulao",
    "Seafood & Egg": "Coastal Indian & Dhaba",
    "Desserts": "Indian Sweets & Artisanal Bakery",
    "Desserts & Beverages": "Traditional Indian Beverages & Sweets",
}

_PORTION_BY_CAT = {
    "Biryani": "Single generous handi (~450g, serves 1–2)",
    "Starters": "6–8 pieces per plate (shareable starter for 2)",
    "Main Course": "320–360g bowl (pairs with 2 breads or rice)",
    "Breads & Naan": "1 hand-stretched flatbread (~110g)",
    "South Indian": "Standard single tiffin plate with sambar & chutneys",
    "Indo-Chinese": "Starter/main bowl (~300g, serves 1–2)",
    "Rice & Noodles": "Full wok/handi portion (~380g)",
    "Seafood & Egg": "Single main plate (~300g)",
    "Desserts": "Single dessert serving (120–160g)",
    "Desserts & Beverages": "Chilled 280ml glass or single clay bowl",
}


def _infer_taste_and_texture(dish: Dish, cat_name: str) -> tuple[str, str]:
    text = f"{dish.name} {dish.short_desc} {' '.join(dish.ingredients or [])}".lower()
    tastes: list[str] = []
    if any(k in text for k in ("butter", "cream", "cashew", "makhani", "rabri", "milk", "yoghurt", "mascarpone")):
        tastes.append("Creamy & rich")
    if any(k in text for k in ("chilli", "pepper", "guntur", "65", "tandoor", "masala")):
        tastes.append("Warmly spiced & savoury")
    if any(k in text for k in ("tamarind", "lemon", "mango", "tomato", "tangy", "chutney")):
        tastes.append("Bright & mildly tangy")
    if "dessert" in cat_name.lower() or any(k in text for k in ("sugar", "syrup", "chocolate", "vanilla", "caramel", "halwa", "jamun", "kulfi")):
        tastes.append("Sweet & aromatic")
    if not tastes:
        tastes.append("Balanced savoury & aromatic")

    textures: list[str] = []
    if any(k in text for k in ("crisp", "crispy", "fried", "flaky", "blister", "dosa", "vada")):
        textures.append("Crisp exterior")
    if any(k in text for k in ("soft", "velvety", "silky", "creamy", "tender", "pillow", "fudgy", "melt")):
        textures.append("Tender & velvety interior")
    if not textures:
        textures.append("Freshly cooked balanced texture")
    return ", ".join(tastes), ", ".join(textures)


def _spice_explanation(spice_level: str) -> str:
    sl = (spice_level or "Medium").lower()
    if sl == "mild":
        return "Gentle aromatic warmth without sharp chilli heat; suitable for spice-sensitive guests."
    if sl == "mild-medium":
        return "Lightly spiced with warm whole spices and minimal lingering chilli heat."
    if sl == "medium":
        return "Balanced everyday Indian spice level with noticeable warmth but moderate heat."
    if sl == "medium-hot":
        return "Pronounced chilli and pepper heat; best for guests who enjoy bold spice."
    return "High chilli heat with intense spice finish; not recommended for spice-sensitive guests."


def extract_review_aspects(review: DishReview) -> dict[str, Any]:
    comment = (review.comment or "").lower()
    return {
        "taste": review.taste_rating or review.overall_rating,
        "flavour": "positive" if any(k in comment for k in ("flavour", "flavor", "aromatic", "rich", "delicious", "smoky")) else "neutral",
        "spice": "hot_noted" if any(k in comment for k in ("spicy", "heat", "chilli", "pepper")) else "balanced",
        "portion_size": review.portion_rating,
        "presentation": review.presentation_rating,
        "freshness": "noted_fresh" if any(k in comment for k in ("fresh", "hot", "warm", "crisp")) else "unspecified",
        "texture": "noted" if any(k in comment for k in ("soft", "crisp", "flaky", "tender", "velvety", "delicate", "thick")) else "unspecified",
        "value_for_money": review.value_rating,
        "customer_satisfaction": "satisfied" if (review.overall_rating or 0) >= 4 else ("mixed" if review.overall_rating else "unrated"),
    }


def classify_nutrition_levels(
    calories_kcal: float | None = None,
    protein_g: float | None = None,
    sugar_g: float | None = None,
    salt_g: float | None = None,
) -> dict[str, str | None]:
    """Classify per-serving nutrition values into Low/Medium/High using application-level guidance.

    These simplified comparisons are for general guidance only, not medical or dietary recommendations.
    Missing (None) values remain None and are never coerced to zero or classified.
    """
    def _cal_level(v: float | None) -> str | None:
        if v is None:
            return None
        if v <= 250.0:
            return "Low"
        if v <= 550.0:
            return "Medium"
        return "High"

    def _protein_level(v: float | None) -> str | None:
        if v is None:
            return None
        if v < 10.0:
            return "Low"
        if v <= 20.0:
            return "Medium"
        return "High"

    def _sugar_level(v: float | None) -> str | None:
        if v is None:
            return None
        if v <= 5.0:
            return "Low"
        if v <= 15.0:
            return "Medium"
        return "High"

    def _salt_level(v: float | None) -> str | None:
        if v is None:
            return None
        if v <= 0.6:
            return "Low"
        if v <= 1.5:
            return "Medium"
        return "High"

    return {
        "calories": _cal_level(calories_kcal),
        "protein": _protein_level(protein_g),
        "sugar": _sugar_level(sugar_g),
        "salt": _salt_level(salt_g),
    }


def normalize_nutrition_info(raw_nutrition: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize a nutrition_info dict, returning None if all nutrient values are missing.

    Preserves existing source/verification_status and defaults admin-entered records
    to 'restaurant_reported_unverified' (never auto-labeling as lab_verified).
    """
    if not raw_nutrition or not isinstance(raw_nutrition, dict):
        return None

    def _to_float_or_none(val: Any) -> float | None:
        if val is None or val == "":
            return None
        try:
            f = float(val)
            return round(f, 2) if f >= 0 else None
        except (TypeError, ValueError):
            return None

    cal = _to_float_or_none(raw_nutrition.get("calories_kcal"))
    prot = _to_float_or_none(raw_nutrition.get("protein_g"))
    sug = _to_float_or_none(raw_nutrition.get("sugar_g"))
    salt = _to_float_or_none(raw_nutrition.get("salt_g"))

    if cal is None and prot is None and sug is None and salt is None:
        return None

    serving_size = str(raw_nutrition.get("serving_size") or "").strip() or None
    source = str(raw_nutrition.get("source") or "").strip() or "admin_entered"
    data_status = str(raw_nutrition.get("data_status") or "").strip() or (
        "simulated_demo" if source == "simulated_demo" else "admin_entered"
    )
    raw_verif = str(raw_nutrition.get("verification_status") or "").strip()
    if data_status == "simulated_demo":
        verification_status = "simulated_demo"
    elif not raw_verif or (source == "admin_entered" and raw_verif == "lab_verified"):
        verification_status = "restaurant_reported_unverified"
    else:
        verification_status = raw_verif

    return {
        "calories_kcal": cal,
        "protein_g": prot,
        "sugar_g": sug,
        "salt_g": salt,
        "serving_size": serving_size,
        "levels": classify_nutrition_levels(cal, prot, sug, salt),
        "source": source,
        "data_status": data_status,
        "verification_status": verification_status,
    }


def format_nutrition_evidence(dish_name: str, nutrition_info: dict[str, Any] | None) -> tuple[str, str]:
    """Format DishEvidence text and verification_status for nutrition_info."""
    if not nutrition_info:
        return (
            f"Nutritional values (calories, protein, sugar, salt) are not available for {dish_name}.",
            "unknown",
        )
    levels = nutrition_info.get("levels") or {}
    parts = [
        f"Calories: {nutrition_info['calories_kcal']} kcal ({levels['calories']})"
        if nutrition_info.get("calories_kcal") is not None else "Calories: N/A",
        f"Protein: {nutrition_info['protein_g']} g ({levels['protein']})"
        if nutrition_info.get("protein_g") is not None else "Protein: N/A",
        f"Sugar: {nutrition_info['sugar_g']} g ({levels['sugar']})"
        if nutrition_info.get("sugar_g") is not None else "Sugar: N/A",
        f"Salt: {nutrition_info['salt_g']} g ({levels['salt']})"
        if nutrition_info.get("salt_g") is not None else "Salt: N/A",
    ]
    serving = f" Serving size: {nutrition_info['serving_size']}." if nutrition_info.get("serving_size") else ""
    verif = nutrition_info.get("verification_status") or "restaurant_reported_unverified"
    return (
        f"Per-serving nutritional information for {dish_name} ({verif}): {', '.join(parts)}.{serving}",
        verif,
    )


def enrich_and_sync_knowledge(db: Session, restaurant_id: str = "mr-biriyaniwala") -> dict[str, int]:
    """Populate structured Dish.knowledge_meta, Review aspects, and 11-category DishEvidence rows idempotently."""
    rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not rest:
        return {"dishes_enriched": 0, "evidence_upserted": 0, "reviews_updated": 0}

    cats = {c.id: c.name for c in db.query(Category).filter(Category.restaurant_id == restaurant_id).all()}
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id, Dish.is_archived.is_(False)).all()
    reviews = db.query(DishReview).filter(DishReview.restaurant_id == restaurant_id).all()

    rev_by_dish: dict[str, list[DishReview]] = {}
    reviews_updated = 0
    for rev in reviews:
        if rev.moderation_status == "approved":
            rev_by_dish.setdefault(rev.dish_id, []).append(rev)
        if not rev.order_id and rev.provenance != "synthetic_demonstration":
            rev.provenance = "synthetic_demonstration"
            reviews_updated += 1
        aspects = extract_review_aspects(rev)
        if rev.extracted_aspects != aspects:
            rev.extracted_aspects = aspects
            reviews_updated += 1

    dishes_enriched = 0
    evidence_upserted = 0

    for d in dishes:
        cat_name = cats.get(d.category_id, "Menu")
        existing_km = dict(d.knowledge_meta or {})
        is_verified = existing_km.get("verification_status") == "verified_restaurant"
        taste_profile, texture = _infer_taste_and_texture(d, cat_name)
        ings = list(d.ingredients or [])
        main_ings = ings[:3]
        seasonings = [x for x in ings[3:] if any(s in x.lower() for s in ("spic", "chilli", "pepper", "masala", "garlic", "ginger", "cardamom", "saffron", "cumin", "soy", "syrup"))]
        garnishes = [x for x in ings if any(g in x.lower() for g in ("coriander", "mint", "pistachio", "almond", "cashew", "onion", "sesame", "rose"))]

        km = {
            "alternative_names": existing_km.get("alternative_names") or _ALT_NAMES.get(d.id, []),
            "subcategory": existing_km.get("subcategory") or cat_name,
            "cuisine": existing_km.get("cuisine") or _CUISINE_BY_CAT.get(cat_name, rest.cuisine_type),
            "main_ingredients": existing_km.get("main_ingredients") or main_ings,
            "sauces_seasonings": existing_km.get("sauces_seasonings") or seasonings,
            "garnishes": existing_km.get("garnishes") or garnishes,
            "taste_profile": existing_km.get("taste_profile") or taste_profile,
            "texture": existing_km.get("texture") or texture,
            "spice_explanation": existing_km.get("spice_explanation") or _spice_explanation(d.spice_level),
            "serving_style": existing_km.get("serving_style") or f"Served fresh from the {rest.name} kitchen",
            "portion_size": existing_km.get("portion_size") or _PORTION_BY_CAT.get(cat_name, "Standard single restaurant serving"),
            "customization_options": existing_km.get("customization_options") or ["Spice level adjustment on request"],
            "unknown_allergens": existing_km.get("unknown_allergens") or ["Trace cross-contact allergens unverified"],
            "cross_contamination_info": existing_km.get("cross_contamination_info") or (
                "Prepared in a shared restaurant kitchen handling dairy, wheat/gluten, nuts, soy, and seafood."
            ),
            "nutrition_info": normalize_nutrition_info(existing_km.get("nutrition_info")),
            "evidence_source": existing_km.get("evidence_source") or "synthetic_demonstration_catalog",
            "verification_status": existing_km.get("verification_status") or "synthetic_demonstration",
        }
        if not is_verified and d.knowledge_meta != km:
            d.knowledge_meta = km
            dishes_enriched += 1

        # Build 11 non-repetitive evidence documents per dish
        d_revs = rev_by_dish.get(d.id, [])
        if d_revs:
            rated = [r.overall_rating for r in d_revs if r.overall_rating is not None]
            avg = round(sum(rated) / len(rated), 1) if rated else None
            excerpts = [f'"{r.comment}" ({r.provenance})' for r in d_revs if (r.comment or "").strip()][:3]
            rev_content = (
                f"{d.name} has {len(d_revs)} review(s) (avg rating {avg}/5). "
                f"Excerpts: {' | '.join(excerpts) if excerpts else 'Ratings without written text.'}"
            )
            rev_verif = d_revs[0].provenance
        else:
            rev_content = f"No verified customer reviews are recorded for {d.name} yet."
            rev_verif = "unknown"

        nut_info = km.get("nutrition_info")
        nut_content, nut_verif = format_nutrition_evidence(d.name, nut_info)

        diet_str = ", ".join(d.dietary_suitability or []) or d.dietary_classification
        known_all = ", ".join(d.allergens or []) or "No major allergens listed"
        alt_str = f" Also known as: {', '.join(km['alternative_names'])}." if km["alternative_names"] else ""

        docs_spec: list[tuple[str, str, str]] = [
            ("general_description", f"{d.name} ({cat_name}, {km['cuisine']}): {d.detailed_desc or d.short_desc}{alt_str} Price: {rest.currency_symbol}{float(d.price):.0f}. Status: {'Available' if d.is_available else 'Currently unavailable'}.", km["verification_status"]),
            ("ingredients", f"Documented ingredients for {d.name}: {', '.join(ings) if ings else 'Not specified'}. Main: {', '.join(km['main_ingredients']) or 'See list'}. Seasonings: {', '.join(km['sauces_seasonings']) or 'House spice blend'}.", km["verification_status"]),
            ("taste_flavour", f"Taste & texture profile for {d.name}: {km['taste_profile']}. Texture: {km['texture']}.", km["verification_status"]),
            ("spice_profile", f"Spice classification for {d.name}: {d.spice_level}. {km['spice_explanation']}", km["verification_status"]),
            ("preparation", f"Preparation method for {d.name}: {d.prep_method or 'Kitchen prepared'} (typical prep time: {d.prep_time}). Serving style: {km['serving_style']}.", km["verification_status"]),
            ("dietary_suitability", f"Dietary classification for {d.name}: {d.dietary_classification} ({diet_str}). Vegan suitability is not guaranteed unless explicitly marked vegan.", km["verification_status"]),
            ("allergen_info", f"Known allergens in {d.name}: {known_all}. Unknown/unverified: {', '.join(km['unknown_allergens'])}. Cross-contamination: {km['cross_contamination_info']}", km["verification_status"]),
            ("portion_size", f"Portion size for {d.name}: {km['portion_size']}. Customization: {', '.join(km['customization_options'])}.", km["verification_status"]),
            ("nutrition_info", nut_content, nut_verif),
            ("customer_reviews", rev_content, rev_verif),
            ("faq", f"FAQ for {d.name}: Vegetarian? {'Yes' if d.dietary_classification in ('vegetarian','vegan') else 'No (' + d.dietary_classification + ')'}. Spice level: {d.spice_level}. Price: {rest.currency_symbol}{float(d.price):.0f}.", km["verification_status"]),
        ]

        for ev_cat, content, v_status in docs_spec:
            ev_id = f"ev_{restaurant_id}_{d.id}_{ev_cat}"
            ev = db.query(DishEvidence).filter(DishEvidence.id == ev_id).first()
            if not ev:
                db.add(
                    DishEvidence(
                        id=ev_id,
                        restaurant_id=restaurant_id,
                        dish_id=d.id,
                        dish_name=d.name,
                        evidence_category=ev_cat,
                        content=content,
                        source_type=km["evidence_source"],
                        source_reference=f"dishes:{d.id}",
                        verification_status=v_status,
                    )
                )
                evidence_upserted += 1
            elif ev.verification_status != "verified_restaurant" and (ev.content != content or ev.verification_status != v_status):
                ev.content = content
                ev.dish_name = d.name
                ev.verification_status = v_status
                evidence_upserted += 1

    db.commit()
    return {
        "dishes_enriched": dishes_enriched,
        "evidence_upserted": evidence_upserted,
        "reviews_updated": reviews_updated,
    }


def build_completeness_report(db: Session, restaurant_id: str = "mr-biriyaniwala") -> dict[str, Any]:
    from backend.services.rag_service import get_collection, get_last_rag_error

    cats = {c.id: c.name for c in db.query(Category).filter(Category.restaurant_id == restaurant_id).all()}
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id, Dish.is_archived.is_(False)).all()
    ev_rows = db.query(DishEvidence).filter(DishEvidence.restaurant_id == restaurant_id).all()
    revs = db.query(DishReview).filter(DishReview.restaurant_id == restaurant_id, DishReview.moderation_status == "approved").all()
    rev_dish_ids = {r.dish_id for r in revs}

    veg_count = sum(1 for d in dishes if d.dietary_classification in ("vegetarian", "vegan"))
    nonveg_count = sum(1 for d in dishes if d.dietary_classification in ("non_vegetarian", "eggetarian"))
    dessert_count = sum(1 for d in dishes if "dessert" in cats.get(d.category_id, "").lower() and d.id != "alphonso-mango-lassi")
    with_ing = sum(1 for d in dishes if len(d.ingredients or []) > 0)
    without_ing = len(dishes) - with_ing
    with_spice = sum(1 for d in dishes if bool((d.spice_level or "").strip()))
    with_allergen = sum(1 for d in dishes if len(d.allergens or []) > 0)
    with_nutrition = sum(1 for d in dishes if bool((d.knowledge_meta or {}).get("nutrition_info")))
    with_reviews = sum(1 for d in dishes if d.id in rev_dish_ids)
    unverified_ev = sum(1 for e in ev_rows if e.verification_status in ("unknown", "synthetic_demonstration"))

    chroma_count = 0
    try:
        col, _, _ = get_collection()
        chroma_count = col.count()
    except Exception:
        chroma_count = 0

    return {
        "restaurant_id": restaurant_id,
        "total_menu_dishes": len(dishes),
        "vegetarian_dishes": veg_count,
        "non_vegetarian_and_egg_dishes": nonveg_count,
        "dessert_dishes": dessert_count,
        "dishes_with_complete_ingredients": with_ing,
        "dishes_with_missing_ingredients": without_ing,
        "dishes_with_spice_info": with_spice,
        "dishes_with_allergen_info": with_allergen,
        "dishes_with_nutritional_info": with_nutrition,
        "dishes_with_customer_reviews": with_reviews,
        "total_evidence_documents": len(ev_rows),
        "unverified_or_demo_evidence_documents": unverified_ev,
        "total_chromadb_records": chroma_count,
        "last_retrieval_or_sync_error": get_last_rag_error(),
    }
