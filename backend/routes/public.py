from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import hmac
from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import Category, Customer, DiningSession, Dish, DishReview, Order, OrderItem, Payment, Restaurant, RestaurantTable
from backend.schemas import AssistantQueryRequest, DemoPaymentProcessRequest, PublicOrderCreate, VerifyPaymentRequest
from backend.services.payment_service import DemoPaymentService, RazorpayPaymentService, get_payment_service
from backend.services.rag_service import answer_question

router = APIRouter(prefix="/api/v1", tags=["Public Customer API"])


def _effective_availability(dish: Dish) -> bool:
    if not dish.is_available:
        if dish.unavailable_until and dish.unavailable_until <= datetime.now(timezone.utc):
            return True
        return False
    return True


def _serialize_public_review(r: DishReview, dish_name: str | None = None) -> dict:
    score_for_sentiment = r.overall_rating
    if score_for_sentiment is None:
        dims = [v for v in (r.taste_rating, r.presentation_rating, r.portion_rating, r.value_rating) if v is not None]
        score_for_sentiment = round(sum(dims) / len(dims)) if dims else None
    sentiment = (
        "positive"
        if score_for_sentiment is not None and score_for_sentiment >= 4
        else ("mixed" if score_for_sentiment == 3 else ("critical" if score_for_sentiment is not None else "neutral"))
    )
    return {
        "id": r.id,
        "dishId": r.dish_id,
        "dishName": dish_name,
        "author": r.customer_name,
        "rating": r.overall_rating,
        "tasteRating": r.taste_rating,
        "presentationRating": r.presentation_rating,
        "portionRating": r.portion_rating,
        "valueRating": r.value_rating,
        "recommended": r.recommended,
        "date": r.created_at.strftime("%d %b %Y") if r.created_at else "Verified",
        "sentiment": sentiment,
        "comment": r.comment or "",
        "photoUrl": r.photo_url,
    }


def _serialize_public_dish(dish: Dish, category_name: str, approved_reviews: list[DishReview]) -> dict:
    ratings = [r.overall_rating for r in approved_reviews if r.overall_rating is not None]
    avg_rating = round(sum(ratings) / len(ratings), 1) if ratings else 0.0
    return {
        "id": dish.id,
        "name": dish.name,
        "category": category_name,
        "categoryId": dish.category_id,
        "shortDesc": dish.short_desc,
        "detailedDesc": dish.detailed_desc,
        "price": float(dish.price),
        "image": dish.image_url,
        "heroClipSlug": dish.hero_clip_slug,
        "veg": bool(dish.is_veg),
        "available": _effective_availability(dish),
        "unavailableUntil": dish.unavailable_until.isoformat() if dish.unavailable_until else None,
        "unavailableReason": dish.unavailable_reason or "",
        "featured": bool(dish.is_featured),
        "rating": avg_rating,
        "ratedCount": len(ratings),
        "reviewCount": len(approved_reviews),
        "spiceLevel": dish.spice_level,
        "prepTime": dish.prep_time,
        "prepMethod": dish.prep_method,
        "ingredients": dish.ingredients or [],
        "allergens": dish.allergens or [],
        "dietarySuitability": dish.dietary_suitability or [],
        "reviews": [_serialize_public_review(r, dish.name) for r in approved_reviews],
    }


@router.get("/public/restaurants/{slug}/bootstrap")
def get_restaurant_bootstrap(slug: str, db: Session = Depends(get_db)):
    """Authoritative live state consumed by the customer-facing DishCheck website."""
    restaurant = (
        db.query(Restaurant)
        .filter((Restaurant.slug == slug) | (Restaurant.id == slug))
        .first()
    )
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    categories = (
        db.query(Category)
        .filter(
            Category.restaurant_id == restaurant.id,
            Category.is_archived.is_(False),
            Category.is_active.is_(True),
        )
        .order_by(Category.sort_order.asc(), Category.created_at.asc())
        .all()
    )
    cat_by_id = {c.id: c for c in categories}

    dishes = (
        db.query(Dish)
        .filter(
            Dish.restaurant_id == restaurant.id,
            Dish.is_archived.is_(False),
            Dish.category_id.in_(list(cat_by_id.keys()) or ["__none__"]),
        )
        .order_by(Dish.sort_order.asc(), Dish.created_at.asc())
        .all()
    )

    approved_reviews = (
        db.query(DishReview)
        .filter(
            DishReview.restaurant_id == restaurant.id,
            DishReview.moderation_status == "approved",
        )
        .order_by(DishReview.created_at.desc())
        .all()
    )

    reviews_by_dish: dict[str, list[DishReview]] = {}
    for rev in approved_reviews:
        reviews_by_dish.setdefault(rev.dish_id, []).append(rev)

    dish_payload = [
        _serialize_public_dish(d, cat_by_id[d.category_id].name, reviews_by_dish.get(d.id, []))
        for d in dishes
        if d.category_id in cat_by_id
    ]
    dish_name_map = {d.id: d.name for d in dishes}

    all_ratings = [r.overall_rating for r in approved_reviews if r.overall_rating is not None]
    avg_overall = round(sum(all_ratings) / len(all_ratings), 1) if all_ratings else 0.0

    schedule_int_keys = {}
    for k, v in (restaurant.schedule or {}).items():
        try:
            schedule_int_keys[int(k)] = v
        except (TypeError, ValueError):
            schedule_int_keys[k] = v

    return {
        "id": restaurant.id,
        "slug": restaurant.slug,
        "name": restaurant.name,
        "namePrefix": restaurant.name_prefix,
        "nameEmphasis": restaurant.name_emphasis,
        "tagline": restaurant.tagline,
        "cuisineType": restaurant.cuisine_type,
        "atmosphere": restaurant.atmosphere,
        "story": restaurant.story,
        "promoBanner": restaurant.promo_banner or "",
        "currencySymbol": restaurant.currency_symbol,
        "orderingEnabled": restaurant.ordering_enabled,
        "paymentMode": settings.PAYMENT_MODE,
        "taxRate": float(restaurant.tax_rate),
        "packagingFee": float(restaurant.packaging_fee),
        "supportsCod": restaurant.supports_cod,
        "isOpenOverride": restaurant.is_open_override,
        "googleReviewUrl": restaurant.google_review_url,
        "city": restaurant.city,
        "neighborhood": restaurant.neighborhood,
        "timezone": restaurant.timezone_name,
        "address": restaurant.address,
        "phone": restaurant.phone,
        "phoneHref": restaurant.phone_href,
        "email": restaurant.email,
        "instagram": restaurant.instagram,
        "instagramUrl": restaurant.instagram_url,
        "mapUrl": restaurant.map_url,
        "hoursSummary": restaurant.hours_summary,
        "hoursDetail": restaurant.hours_detail,
        "schedule": schedule_int_keys,
        "theme": restaurant.theme or {},
        "hero": restaurant.hero_config or {},
        "media": restaurant.media_config or {},
        "featuredCategories": restaurant.featured_categories or [],
        "categories": [c.name for c in categories],
        "categoryObjects": [
            {
                "id": c.id,
                "name": c.name,
                "slug": c.slug,
                "description": c.description,
                "imageUrl": c.image_url,
                "sortOrder": c.sort_order,
            }
            for c in categories
        ],
        "dishes": dish_payload,
        "reviewsSection": {
            "overallRating": avg_overall,
            "totalReviews": len(approved_reviews),
            "disclosure": "Showing verified admin-approved DishCheck guest reviews.",
            "items": [
                {
                    "author": r.customer_name,
                    "dish": dish_name_map.get(r.dish_id, "Kitchen Dish"),
                    "rating": r.overall_rating,
                    "sentiment": "Positive" if (r.overall_rating is not None and r.overall_rating >= 4) else ("Guest Note" if r.overall_rating is None else "Constructive"),
                    "quote": r.comment,
                }
                for r in approved_reviews[:8]
                if r.comment
            ],
        },
    }


@router.post("/orders")
def create_public_order(payload: PublicOrderCreate, db: Session = Depends(get_db)):
    """Create a validated customer order using authoritative DB dish availability & pricing."""
    if payload.idempotency_key:
        existing = db.query(Order).filter(Order.idempotency_key == payload.idempotency_key).first()
        if existing:
            return _serialize_order_response(existing)

    restaurant = (
        db.query(Restaurant)
        .filter(
            (Restaurant.id == (payload.restaurant_id or payload.restaurant_slug))
            | (Restaurant.slug == (payload.restaurant_slug or payload.restaurant_id))
        )
        .first()
    )
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    if not restaurant.ordering_enabled:
        raise HTTPException(status_code=403, detail="Ordering is currently paused for this restaurant.")
    if payload.payment_method in {"cod", "pay_at_table"} and not restaurant.supports_cod:
        raise HTTPException(status_code=400, detail="Cash on Delivery / Pay at Table is disabled.")

    dish_ids = [it.dish_id for it in payload.items]
    dishes = (
        db.query(Dish)
        .filter(Dish.restaurant_id == restaurant.id, Dish.id.in_(dish_ids))
        .all()
    )
    dish_map = {d.id: d for d in dishes}
    active_cat_ids = {
        c.id
        for c in db.query(Category)
        .filter(Category.restaurant_id == restaurant.id, Category.is_active.is_(True), Category.is_archived.is_(False))
        .all()
    }

    subtotal = Decimal("0.00")
    order_items: list[OrderItem] = []

    for item_in in payload.items:
        dish = dish_map.get(item_in.dish_id)
        if not dish or dish.is_archived or dish.category_id not in active_cat_ids:
            raise HTTPException(status_code=404, detail=f"Dish '{item_in.dish_id}' is no longer on the active menu.")
        if not _effective_availability(dish):
            raise HTTPException(
                status_code=409,
                detail=f"'{dish.name}' is currently unavailable. Please remove it from your tray to continue.",
            )
        line_total = (dish.price * item_in.quantity).quantize(Decimal("0.01"))
        subtotal += line_total
        order_items.append(
            OrderItem(
                dish_id=dish.id,
                dish_name_snapshot=dish.name,
                unit_price_snapshot=dish.price,
                quantity=item_in.quantity,
                line_total=line_total,
            )
        )

    tax_amount = (subtotal * restaurant.tax_rate).quantize(Decimal("0.01"))
    packaging_fee = restaurant.packaging_fee if subtotal > 0 else Decimal("0.00")
    total_amount = (subtotal + tax_amount + packaging_fee).quantize(Decimal("0.01"))

    # Create or match customer record conservatively
    customer = Customer(
        restaurant_id=restaurant.id,
        name=(payload.customer_name or "Table Guest").strip() or "Table Guest",
        phone=payload.customer_phone.strip() if payload.customer_phone and payload.consent_contact else None,
        email=payload.customer_email.strip() if payload.customer_email and payload.consent_contact else None,
        consent_contact=bool(payload.consent_contact),
    )
    db.add(customer)
    db.flush()

    now_str = datetime.now(timezone.utc).strftime("%y%m%d")
    order_id = f"DC-{now_str}-{uuid.uuid4().hex[:6].upper()}"
    is_offline = payload.payment_method in {"cod", "pay_at_table"}
    payment_service = get_payment_service()

    # Validate QR / dining session tokens against this restaurant (never trust raw table IDs)
    resolved_table_id = None
    resolved_session_id = None
    resolved_table_number = (payload.table_number or "Table").strip() or "Table"
    resolved_source = "customer_website"

    if payload.dining_session_token:
        ds = db.query(DiningSession).filter(DiningSession.session_token == payload.dining_session_token.strip()).first()
        if not ds or ds.restaurant_id != restaurant.id or ds.status != "active":
            raise HTTPException(status_code=403, detail="Invalid or closed dining session token.")
        tbl = db.query(RestaurantTable).filter(RestaurantTable.id == ds.table_id, RestaurantTable.restaurant_id == restaurant.id).first()
        if not tbl or not tbl.is_active or tbl.operational_status in ("blocked", "inactive"):
            raise HTTPException(status_code=409, detail="Table is no longer active.")
        resolved_table_id = tbl.id
        resolved_session_id = ds.id
        resolved_table_number = tbl.table_number
        resolved_source = "customer_qr" if (payload.table_qr_token or ds.session_source == "qr") else "customer_website"
    elif payload.table_qr_token:
        tbl = db.query(RestaurantTable).filter(RestaurantTable.qr_token == payload.table_qr_token.strip()).first()
        if not tbl or tbl.restaurant_id != restaurant.id or not tbl.is_active or tbl.operational_status in ("blocked", "inactive"):
            raise HTTPException(status_code=403, detail="Invalid or inactive table QR token for this restaurant.")
        from backend.services.reservation_service import start_dining_session
        ds = db.query(DiningSession).filter(DiningSession.table_id == tbl.id, DiningSession.status == "active").first()
        if not ds:
            ds = start_dining_session(db, restaurant_id=restaurant.id, table=tbl, customer_name=customer.name, guest_count=tbl.capacity, session_source="qr")
        resolved_table_id = tbl.id
        resolved_session_id = ds.id
        resolved_table_number = tbl.table_number
        resolved_source = "customer_qr"

    order = Order(
        id=order_id,
        restaurant_id=restaurant.id,
        customer_id=customer.id,
        customer_name=customer.name,
        table_number=resolved_table_number,
        table_id=resolved_table_id,
        dining_session_id=resolved_session_id,
        order_source=resolved_source,
        subtotal=subtotal,
        tax_amount=tax_amount,
        packaging_fee=packaging_fee,
        total_amount=total_amount,
        payment_method=payload.payment_method,
        payment_status="pending",
        status="pending",
        status_history=[
            {
                "status": "pending",
                "at": datetime.now(timezone.utc).isoformat(),
                "by": "customer",
                "note": (
                    f"Order placed via digital table menu ({payment_service.mode_name} mode)"
                ),
            }
        ],
        idempotency_key=payload.idempotency_key,
        estimated_prep_time="20–25 mins",
    )
    db.add(order)
    db.flush()

    for oi in order_items:
        oi.order_id = order.id
        db.add(oi)

    payment = payment_service.create_initial_payment(order, payload.payment_method)
    db.add(payment)
    db.commit()
    db.refresh(order)

    res = _serialize_order_response(order)
    res.update(payment_service.build_checkout_instructions(order, payment, is_offline))
    return res


def _serialize_order_response(order: Order) -> dict:
    latest_payment = sorted(order.payments or [], key=lambda p: p.created_at or datetime.min.replace(tzinfo=timezone.utc))[-1] if order.payments else None
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "customer_name": order.customer_name,
        "table_number": order.table_number,
        "table_id": getattr(order, "table_id", None),
        "dining_session_id": getattr(order, "dining_session_id", None),
        "order_source": getattr(order, "order_source", "customer_website"),
        "status": order.status,
        "payment_status": order.payment_status,
        "payment_method": order.payment_method,
        "payment_mode": latest_payment.payment_mode if latest_payment else settings.PAYMENT_MODE,
        "transaction_ref": latest_payment.transaction_ref if latest_payment else None,
        "subtotal": float(order.subtotal),
        "tax_amount": float(order.tax_amount),
        "packaging_fee": float(order.packaging_fee),
        "total_amount": float(order.total_amount),
        "estimated_prep_time": order.estimated_prep_time,
        "status_history": order.status_history or [],
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "processed_at": (
            latest_payment.gateway_payload.get("processed_at")
            if latest_payment and isinstance(latest_payment.gateway_payload, dict)
            else None
        ),
        "items": [
            {
                "dish_id": it.dish_id,
                "name": it.dish_name_snapshot,
                "unit_price": float(it.unit_price_snapshot),
                "quantity": it.quantity,
                "line_total": float(it.line_total),
            }
            for it in order.items
        ],
    }


@router.get("/orders/{order_id}")
def get_public_order_status(order_id: str, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return _serialize_order_response(order)


@router.post("/payments/demo/process")
def process_demo_payment(payload: DemoPaymentProcessRequest, db: Session = Depends(get_db)):
    """Simulate a demo payment attempt without touching any external gateway or real money."""
    order = db.query(Order).filter(Order.id == payload.order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    result = DemoPaymentService().verify_or_complete_payment(
        db=db,
        order=order,
        payment_method=payload.payment_method,
        payload_data={
            "simulate_outcome": payload.simulate_outcome,
            "failure_reason": payload.failure_reason,
            "method_label": payload.method_label,
        },
    )
    return {
        "paid": result["paid"],
        "payment_mode": result["payment_mode"],
        "payment_status": result["payment_status"],
        "payment_id": result["payment_id"],
        "transaction_ref": result["transaction_ref"],
        "payment_method": result["payment_method"],
        "method_label": result["method_label"],
        "failure_reason": result["failure_reason"],
        "processed_at": result["processed_at"],
        "order": _serialize_order_response(result["order"]),
    }


@router.post("/payments/verify")
def verify_public_payment(payload: VerifyPaymentRequest, db: Session = Depends(get_db)):
    """Verify online payment signature via configured Razorpay secret; never simulates success."""
    order = db.query(Order).filter(Order.id == payload.order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    result = RazorpayPaymentService().verify_or_complete_payment(
        db=db,
        order=order,
        payment_method=payload.payment_method,
        payload_data={"gateway_response": payload.gateway_response},
    )
    return {"paid": True, "order": _serialize_order_response(result["order"])}


def _parse_optional_rating(val) -> int | None:
    if val is None or val == "" or str(val).strip().lower() in {"null", "none", "undefined"}:
        return None
    try:
        parsed = int(val)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Ratings must be an integer between 1 and 5.") from exc
    if parsed < 1 or parsed > 5:
        raise HTTPException(status_code=400, detail="Ratings must be between 1 and 5.")
    return parsed


def _parse_optional_bool(val) -> bool | None:
    if val is None or val == "" or str(val).strip().lower() in {"null", "none", "undefined"}:
        return None
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in {"1", "true", "yes", "on"}:
        return True
    if s in {"0", "false", "no", "off"}:
        return False
    return None


@router.get("/reviews/dish/{dish_id}")
def get_public_dish_reviews(dish_id: str, db: Session = Depends(get_db)):
    """Fetch approved DishCheck reviews for a single dish (never exposes pending/rejected)."""
    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.is_archived.is_(False)).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")

    approved = (
        db.query(DishReview)
        .filter(DishReview.dish_id == dish.id, DishReview.moderation_status == "approved")
        .order_by(DishReview.created_at.desc())
        .all()
    )
    ratings = [r.overall_rating for r in approved if r.overall_rating is not None]
    avg_rating = round(sum(ratings) / len(ratings), 1) if ratings else 0.0
    return {
        "dish_id": dish.id,
        "dish_name": dish.name,
        "average_rating": avg_rating,
        "rated_count": len(ratings),
        "review_count": len(approved),
        "items": [_serialize_public_review(r, dish.name) for r in approved],
    }


@router.get("/reviews/order/{order_id}")
def get_order_reviews(order_id: str, db: Session = Depends(get_db)):
    """Fetch customer's submitted reviews for a specific order (without exposing customer PII)."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    reviews = (
        db.query(DishReview)
        .filter(DishReview.order_id == order.id)
        .order_by(DishReview.created_at.desc())
        .all()
    )
    dish_names = {it.dish_id: it.dish_name_snapshot for it in order.items if it.dish_id}
    return {
        "order_id": order.id,
        "reviewed_dish_ids": [r.dish_id for r in reviews],
        "items": [
            {
                "id": r.id,
                "order_id": r.order_id,
                "dish_id": r.dish_id,
                "dish_name": dish_names.get(r.dish_id, r.dish_id),
                "overall_rating": r.overall_rating,
                "taste_rating": r.taste_rating,
                "presentation_rating": r.presentation_rating,
                "portion_rating": r.portion_rating,
                "value_rating": r.value_rating,
                "recommended": r.recommended,
                "comment": r.comment,
                "moderation_status": r.moderation_status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in reviews
        ],
    }


@router.post("/reviews")
async def create_public_review(request: Request, db: Session = Depends(get_db)):
    """Accept JSON or multipart dish review with optional dimensions; prevents empty/duplicate order reviews."""
    content_type = request.headers.get("content-type", "")
    photo_url: str | None = None

    if "multipart/form-data" in content_type:
        form = await request.form()
        dish_id = str(form.get("dish_id") or "").strip()
        restaurant_id = str(form.get("restaurant_id") or "").strip() or None
        order_id = str(form.get("order_id") or "").strip() or None
        customer_name = str(form.get("customer_name") or "Guest").strip()[:120] or "Guest"
        overall_rating = _parse_optional_rating(form.get("overall_rating"))
        taste_rating = _parse_optional_rating(form.get("taste_rating"))
        presentation_rating = _parse_optional_rating(form.get("presentation_rating"))
        portion_rating = _parse_optional_rating(form.get("portion_rating"))
        value_rating = _parse_optional_rating(form.get("value_rating"))
        recommended = _parse_optional_bool(form.get("recommended"))
        raw_comment = str(form.get("comment") or "").strip()[:1500]
        comment = raw_comment or None
        update_existing = _parse_optional_bool(form.get("update_existing")) is True
        photo = form.get("photo")
        if photo and hasattr(photo, "filename") and photo.filename:
            ext = Path(photo.filename).suffix.lower()
            if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                raise HTTPException(status_code=400, detail="Unsupported review photo format.")
            raw = await photo.read()
            if len(raw) > 5 * 1024 * 1024:
                raise HTTPException(status_code=400, detail="Review photo exceeds 5MB limit.")
            fname = f"rev_{uuid.uuid4().hex[:12]}{ext}"
            (settings.UPLOAD_DIR / fname).write_bytes(raw)
            photo_url = f"/uploads/{fname}"
    else:
        body = await request.json()
        dish_id = str(body.get("dish_id") or "").strip()
        restaurant_id = str(body.get("restaurant_id") or "").strip() or None
        order_id = str(body.get("order_id") or "").strip() or None
        customer_name = str(body.get("customer_name") or "Guest").strip()[:120] or "Guest"
        overall_rating = _parse_optional_rating(body.get("overall_rating"))
        taste_rating = _parse_optional_rating(body.get("taste_rating"))
        presentation_rating = _parse_optional_rating(body.get("presentation_rating"))
        portion_rating = _parse_optional_rating(body.get("portion_rating"))
        value_rating = _parse_optional_rating(body.get("value_rating"))
        recommended = _parse_optional_bool(body.get("recommended"))
        raw_comment = str(body.get("comment") or "").strip()[:1500]
        comment = raw_comment or None
        update_existing = bool(body.get("update_existing", False))

    has_any_rating = any(
        v is not None
        for v in (overall_rating, taste_rating, presentation_rating, portion_rating, value_rating)
    )
    if not has_any_rating and not comment and not photo_url:
        raise HTTPException(
            status_code=400,
            detail="Please provide at least one rating or written feedback before submitting.",
        )

    dish = db.query(Dish).filter(Dish.id == dish_id, Dish.is_archived.is_(False)).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")

    linked_customer_id = None
    if order_id:
        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise HTTPException(status_code=404, detail="Associated order not found.")
        if order.restaurant_id != dish.restaurant_id:
            raise HTTPException(status_code=400, detail="Dish does not belong to the order's restaurant.")
        ordered_dish_ids = {it.dish_id for it in order.items if it.dish_id}
        if dish.id not in ordered_dish_ids:
            raise HTTPException(
                status_code=403,
                detail="You can only submit an order review for dishes included in that order.",
            )
        linked_customer_id = order.customer_id

        existing = (
            db.query(DishReview)
            .filter(DishReview.order_id == order.id, DishReview.dish_id == dish.id)
            .first()
        )
        if existing:
            if update_existing and existing.moderation_status == "pending":
                existing.overall_rating = overall_rating
                existing.taste_rating = taste_rating
                existing.presentation_rating = presentation_rating
                existing.portion_rating = portion_rating
                existing.value_rating = value_rating
                existing.recommended = recommended
                existing.comment = comment
                if photo_url:
                    existing.photo_url = photo_url
                hist = list(existing.moderation_history or [])
                hist.append(
                    {
                        "status": "pending",
                        "at": datetime.now(timezone.utc).isoformat(),
                        "by": "customer",
                        "note": "Updated pending DishCheck review",
                    }
                )
                existing.moderation_history = hist
                db.commit()
                return {
                    "id": existing.id,
                    "order_id": existing.order_id,
                    "dish_id": existing.dish_id,
                    "moderation_status": existing.moderation_status,
                    "updated": True,
                    "message": "Your DishCheck review was updated and is awaiting restaurant moderation.",
                }
            raise HTTPException(
                status_code=409,
                detail="A review for this dish from this order has already been submitted.",
            )

    review = DishReview(
        restaurant_id=restaurant_id or dish.restaurant_id,
        dish_id=dish.id,
        order_id=order_id,
        customer_id=linked_customer_id,
        customer_name=customer_name,
        overall_rating=overall_rating,
        taste_rating=taste_rating,
        presentation_rating=presentation_rating,
        portion_rating=portion_rating,
        value_rating=value_rating,
        recommended=recommended,
        comment=comment,
        photo_url=photo_url,
        moderation_status="pending",
        moderation_history=[
            {
                "status": "pending",
                "at": datetime.now(timezone.utc).isoformat(),
                "by": "customer",
                "note": "Submitted via DishCheck",
            }
        ],
    )
    db.add(review)
    db.commit()
    return {
        "id": review.id,
        "order_id": review.order_id,
        "dish_id": review.dish_id,
        "moderation_status": review.moderation_status,
        "message": "Review submitted and awaiting restaurant moderation before appearing publicly.",
    }


@router.get("/assistant/health")
def get_assistant_health():
    from backend.services.rag_service import get_rag_health
    return get_rag_health()


@router.post("/assistant/query")
def query_dishcheck_assistant(payload: AssistantQueryRequest, db: Session = Depends(get_db)):
    """Local CPU FastEmbed + ChromaDB RAG endpoint scoped strictly to the active restaurant."""
    import logging
    q_text = payload.question.strip()
    if not q_text:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    try:
        return answer_question(
            db=db,
            restaurant_id=payload.restaurant_id,
            restaurant_slug=payload.restaurant_slug,
            restaurant_name=payload.restaurant_name,
            selected_dish=payload.selected_dish,
            question=q_text,
            language=payload.language,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logging.getLogger("dishcheck.rag").exception("RAG query failed for %s: %s", payload.restaurant_slug or payload.restaurant_id, exc)
        raise HTTPException(
            status_code=503,
            detail="Menu and review retrieval is temporarily unavailable. Please try again shortly.",
        )
