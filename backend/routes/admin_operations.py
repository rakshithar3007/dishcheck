from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
import httpx
from sqlalchemy.orm import Session

from backend.audit import record_audit
from backend.auth import (
    ROLE_PERMISSIONS,
    hash_password,
    require_permissions,
    resolve_user_permissions,
)
from backend.config import settings
from backend.database import get_db
from backend.models import (
    AdminUser,
    AuditLog,
    Customer,
    Dish,
    DishReview,
    InventoryItem,
    Order,
    Payment,
    Restaurant,
)
from backend.schemas import (
    InventoryCreate,
    InventoryUpdate,
    OrderStatusUpdate,
    PaymentRefundRequest,
    ReviewModerationUpdate,
    StaffCreate,
    StaffUpdate,
    WebsiteContentUpdate,
)

router = APIRouter(prefix="/api/v1/admin", tags=["Admin Operations & Governance"])

ALLOWED_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"accepted", "cancelled"},
    "accepted": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def _aware(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 5 · Orders Management
# ---------------------------------------------------------------------------
def _serialize_order(o: Order) -> dict:
    total_qty = sum(it.quantity for it in o.items)
    latest_payment = sorted(o.payments or [], key=lambda p: _aware(p.created_at))[-1] if o.payments else None
    return {
        "id": o.id,
        "customer_id": o.customer_id,
        "customer_name": o.customer_name,
        "table_number": o.table_number,
        "table_id": getattr(o, "table_id", None),
        "dining_session_id": getattr(o, "dining_session_id", None),
        "reservation_id": getattr(o, "reservation_id", None),
        "order_source": getattr(o, "order_source", "customer_website"),
        "items": [
            {
                "id": it.id,
                "dish_id": it.dish_id,
                "name": it.dish_name_snapshot,
                "unit_price": float(it.unit_price_snapshot),
                "quantity": it.quantity,
                "line_total": float(it.line_total),
            }
            for it in o.items
        ],
        "items_summary": ", ".join(f"{it.quantity}× {it.dish_name_snapshot}" for it in o.items),
        "total_quantity": total_qty,
        "subtotal": float(o.subtotal),
        "tax_amount": float(o.tax_amount),
        "packaging_fee": float(o.packaging_fee),
        "total_amount": float(o.total_amount),
        "payment_method": o.payment_method,
        "payment_status": o.payment_status,
        "payment_mode": latest_payment.payment_mode if latest_payment else "razorpay",
        "transaction_ref": latest_payment.transaction_ref if latest_payment else None,
        "status": o.status,
        "allowed_next_statuses": sorted(ALLOWED_ORDER_TRANSITIONS.get(o.status, set())),
        "status_history": o.status_history or [],
        "estimated_prep_time": o.estimated_prep_time,
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "updated_at": o.updated_at.isoformat() if o.updated_at else None,
    }


@router.get("/orders")
def list_admin_orders(
    q: str = "",
    status: str = "",
    payment_status: str = "",
    today_only: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    user: AdminUser = Depends(require_permissions("orders.read")),
    db: Session = Depends(get_db),
):
    query = db.query(Order).filter(Order.restaurant_id == user.restaurant_id)
    if status:
        query = query.filter(Order.status == status)
    if payment_status:
        query = query.filter(Order.payment_status == payment_status)
    orders = query.order_by(Order.created_at.desc()).all()

    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if today_only:
        orders = [o for o in orders if _aware(o.created_at) >= today_start]
    if start_date:
        s_dt = datetime.fromisoformat(start_date).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc)
        orders = [o for o in orders if _aware(o.created_at) >= s_dt]
    if end_date:
        e_dt = datetime.fromisoformat(end_date).replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=timezone.utc)
        orders = [o for o in orders if _aware(o.created_at) <= e_dt]

    if q.strip():
        needle = q.strip().lower()
        orders = [
            o
            for o in orders
            if needle in o.id.lower()
            or needle in o.customer_name.lower()
            or needle in o.table_number.lower()
            or any(needle in it.dish_name_snapshot.lower() for it in o.items)
        ]

    return {"items": [_serialize_order(o) for o in orders]}


@router.get("/orders/{order_id}")
def get_admin_order_detail(
    order_id: str,
    user: AdminUser = Depends(require_permissions("orders.read")),
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id, Order.restaurant_id == user.restaurant_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    perms = resolve_user_permissions(user)
    customer = db.query(Customer).filter(Customer.id == order.customer_id).first() if order.customer_id else None
    payments = db.query(Payment).filter(Payment.order_id == order.id).all()

    order_reviews = db.query(DishReview).filter(DishReview.order_id == order.id).order_by(DishReview.created_at.desc()).all()
    dish_name_map = {it.dish_id: it.dish_name_snapshot for it in order.items if it.dish_id}

    data = _serialize_order(order)
    data["customer"] = (
        {
            "id": customer.id,
            "name": customer.name,
            "phone": customer.phone if "customers.pii" in perms else None,
            "email": customer.email if "customers.pii" in perms else None,
        }
        if customer
        else None
    )
    data["payments"] = [
        {
            "id": p.id,
            "method": p.payment_method,
            "payment_mode": p.payment_mode,
            "gateway_provider": p.gateway_provider,
            "status": p.status,
            "amount": float(p.amount),
            "transaction_ref": p.transaction_ref,
            "verified_by_gateway": p.verified_by_gateway,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in payments
    ]
    data["reviews"] = [
        {
            "id": r.id,
            "dish_id": r.dish_id,
            "dish_name": dish_name_map.get(r.dish_id, r.dish_id),
            "overall_rating": r.overall_rating,
            "taste_rating": r.taste_rating,
            "presentation_rating": r.presentation_rating,
            "portion_rating": r.portion_rating,
            "value_rating": r.value_rating,
            "comment": r.comment,
            "moderation_status": r.moderation_status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in order_reviews
    ]
    return data


@router.post("/orders/{order_id}/collect-cash")
def collect_offline_order_cash(
    order_id: str,
    user: AdminUser = Depends(require_permissions("orders.update")),
    db: Session = Depends(get_db),
):
    """Mark a Cash on Delivery or Pay at Table order as paid only after staff confirms collection."""
    order = db.query(Order).filter(Order.id == order_id, Order.restaurant_id == user.restaurant_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.payment_method not in {"cod", "pay_at_table"}:
        raise HTTPException(status_code=400, detail="Only Cash on Delivery or Pay at Table orders can be manually marked paid.")
    if order.payment_status in {"paid", "successful"}:
        return _serialize_order(order)

    payment = db.query(Payment).filter(Payment.order_id == order.id).order_by(Payment.created_at.desc()).first()
    now_iso = datetime.now(timezone.utc).isoformat()
    order.payment_status = "paid"
    history = list(order.status_history or [])
    history.append(
        {
            "status": order.status,
            "at": now_iso,
            "by": user.username,
            "note": f"Offline payment collected ({order.payment_method}) by {user.username}",
        }
    )
    order.status_history = history
    if payment:
        payment.status = "paid"
        payment.verified_by_gateway = False
        payload_dict = dict(payment.gateway_payload or {})
        payload_dict.update({"collected_by": user.username, "collected_at": now_iso})
        payment.gateway_payload = payload_dict

    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="offline_payment_collected",
        target_type="order",
        target_id=order.id,
        details={"payment_method": order.payment_method, "amount": float(order.total_amount)},
    )
    db.commit()
    db.refresh(order)
    return _serialize_order(order)


@router.patch("/orders/{order_id}/status")
def update_order_status(
    order_id: str,
    payload: OrderStatusUpdate,
    user: AdminUser = Depends(require_permissions("orders.update")),
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id, Order.restaurant_id == user.restaurant_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    allowed = ALLOWED_ORDER_TRANSITIONS.get(order.status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid order transition from '{order.status}' to '{payload.status}'.",
        )

    old_status = order.status
    order.status = payload.status
    history = list(order.status_history or [])
    history.append(
        {
            "status": payload.status,
            "at": datetime.now(timezone.utc).isoformat(),
            "by": user.username,
            "note": payload.note.strip() or f"Updated from {old_status} to {payload.status}",
        }
    )
    order.status_history = history

    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="order_status_updated",
        target_type="order",
        target_id=order.id,
        details={"from": old_status, "to": payload.status, "note": payload.note.strip()},
    )
    db.commit()
    db.refresh(order)
    return _serialize_order(order)


# ---------------------------------------------------------------------------
# 6 · Payment Management (Gateway Verified Authority Only)
# ---------------------------------------------------------------------------
@router.get("/payments")
def list_admin_payments(
    status: str = "",
    method: str = "",
    payment_mode: str = "",
    user: AdminUser = Depends(require_permissions("payments.read")),
    db: Session = Depends(get_db),
):
    query = db.query(Payment).filter(Payment.restaurant_id == user.restaurant_id)
    if status:
        query = query.filter(Payment.status == status)
    if method:
        query = query.filter(Payment.payment_method == method)
    if payment_mode:
        query = query.filter(Payment.payment_mode == payment_mode)
    payments = query.order_by(Payment.created_at.desc()).all()

    order_ids = list({p.order_id for p in payments})
    orders_map = {
        o.id: o
        for o in db.query(Order).filter(Order.id.in_(order_ids or ["__none__"])).all()
    }

    return {
        "items": [
            {
                "id": p.id,
                "order_id": p.order_id,
                "customer_name": orders_map[p.order_id].customer_name if p.order_id in orders_map else "Guest",
                "payment_method": p.payment_method,
                "payment_mode": p.payment_mode,
                "is_demo": p.payment_mode == "demo" or str(p.status).startswith("demo_"),
                "gateway_provider": p.gateway_provider,
                "transaction_ref": p.transaction_ref or p.gateway_order_id or "—",
                "amount": float(p.amount),
                "status": p.status,
                "verified_by_gateway": p.verified_by_gateway,
                "failure_reason": (p.gateway_payload or {}).get("failure_reason") if isinstance(p.gateway_payload, dict) else None,
                "refund_ref": p.refund_ref,
                "refund_reason": p.refund_reason,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in payments
        ]
    }


@router.post("/payments/{payment_id}/refund")
def refund_admin_payment(
    payment_id: str,
    payload: PaymentRefundRequest,
    user: AdminUser = Depends(require_permissions("payments.refund")),
    db: Session = Depends(get_db),
):
    payment = db.query(Payment).filter(Payment.id == payment_id, Payment.restaurant_id == user.restaurant_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment record not found.")
    if payment.payment_mode == "demo" or str(payment.status).startswith("demo_"):
        raise HTTPException(status_code=400, detail="Demo transactions cannot be refunded through the live payment gateway.")
    if payment.status != "successful" or not payment.verified_by_gateway:
        raise HTTPException(status_code=400, detail="Only verified successful payments can be refunded.")
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise HTTPException(
            status_code=501,
            detail="Payment gateway credentials (RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET) are not configured for live refunds.",
        )

    # Real Razorpay refund call using server-side secret
    try:
        res = httpx.post(
            f"https://api.razorpay.com/v1/payments/{payment.transaction_ref}/refund",
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            json={"amount": int(payment.amount * 100), "notes": {"reason": payload.reason}},
            timeout=15.0,
        )
        data = res.json()
        if res.status_code >= 400:
            raise HTTPException(status_code=502, detail=data.get("error", {}).get("description", "Gateway refund rejected."))
        refund_id = data.get("id")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to reach payment gateway for refund.") from exc

    payment.status = "refunded"
    payment.refund_ref = refund_id
    payment.refund_reason = payload.reason.strip()

    order = db.query(Order).filter(Order.id == payment.order_id).first()
    if order:
        order.payment_status = "refunded"

    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="payment_refunded",
        target_type="payment",
        target_id=payment.id,
        details={"order_id": payment.order_id, "refund_ref": refund_id, "reason": payload.reason.strip()},
    )
    db.commit()
    return {"id": payment.id, "status": payment.status, "refund_ref": payment.refund_ref}


# ---------------------------------------------------------------------------
# 7 & 8 · DishCheck Reviews & Google Reviews
# ---------------------------------------------------------------------------
@router.get("/reviews")
def list_admin_reviews(
    dish_q: str = "",
    rating: int | None = Query(default=None, ge=1, le=5),
    moderation_status: str = "",
    user: AdminUser = Depends(require_permissions("reviews.read")),
    db: Session = Depends(get_db),
):
    rid = user.restaurant_id
    rest = db.query(Restaurant).filter(Restaurant.id == rid).first()
    dishes = db.query(Dish).filter(Dish.restaurant_id == rid).all()
    dish_map = {d.id: d.name for d in dishes}

    all_reviews = db.query(DishReview).filter(DishReview.restaurant_id == rid).order_by(DishReview.created_at.desc()).all()

    # Overview counts across all reviews (ignoring null fields in averages)
    pending_count = sum(1 for r in all_reviews if r.moderation_status == "pending")
    approved_count = sum(1 for r in all_reviews if r.moderation_status == "approved")
    rejected_count = sum(1 for r in all_reviews if r.moderation_status == "rejected")
    flagged_count = sum(1 for r in all_reviews if r.moderation_status == "flagged")
    applicable_overall = [r.overall_rating for r in all_reviews if r.overall_rating is not None]
    avg_overall = round(sum(applicable_overall) / len(applicable_overall), 2) if applicable_overall else 0.0

    # Review analytics (distribution & per-dish stats computed strictly over applicable ratings)
    rating_dist = {str(star): 0 for star in range(1, 6)}
    for val in applicable_overall:
        rating_dist[str(val)] = rating_dist.get(str(val), 0) + 1

    per_dish_ratings: dict[str, list[int]] = {}
    per_dish_counts: dict[str, int] = {}
    for r in all_reviews:
        per_dish_counts[r.dish_id] = per_dish_counts.get(r.dish_id, 0) + 1
        if r.overall_rating is not None:
            per_dish_ratings.setdefault(r.dish_id, []).append(r.overall_rating)

    dish_averages = [
        {
            "dish_id": did,
            "dish_name": dish_map.get(did, did),
            "review_count": cnt,
            "rated_count": len(per_dish_ratings.get(did, [])),
            "average_rating": (
                round(sum(per_dish_ratings[did]) / len(per_dish_ratings[did]), 2)
                if per_dish_ratings.get(did)
                else None
            ),
        }
        for did, cnt in per_dish_counts.items()
    ]
    most_reviewed = sorted(dish_averages, key=lambda x: x["review_count"], reverse=True)[:5]
    rated_dishes = [d for d in dish_averages if d["average_rating"] is not None]
    highest_rated = sorted(rated_dishes, key=lambda x: (x["average_rating"], x["rated_count"]), reverse=True)[:5]
    lowest_rated = sorted(rated_dishes, key=lambda x: (x["average_rating"], -x["rated_count"]))[:5]
    recent_feedback = [
        {
            "id": r.id,
            "dish_name": dish_map.get(r.dish_id, r.dish_id),
            "customer_name": r.customer_name,
            "overall_rating": r.overall_rating,
            "comment": r.comment,
            "moderation_status": r.moderation_status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in all_reviews
        if (r.comment or "").strip()
    ][:5]

    filtered = list(all_reviews)
    if moderation_status:
        filtered = [r for r in filtered if r.moderation_status == moderation_status]
    if rating is not None:
        filtered = [r for r in filtered if r.overall_rating == rating]

    if dish_q.strip():
        needle = dish_q.strip().lower()
        filtered = [
            r
            for r in filtered
            if needle in dish_map.get(r.dish_id, "").lower()
            or needle in (r.customer_name or "").lower()
            or needle in (r.order_id or "").lower()
            or needle in (r.comment or "").lower()
        ]

    return {
        "overview": {
            "total_reviews": len(all_reviews),
            "pending_reviews": pending_count,
            "approved_reviews": approved_count,
            "rejected_reviews": rejected_count,
            "flagged_reviews": flagged_count,
            "rated_reviews_count": len(applicable_overall),
            "average_overall_rating": avg_overall,
        },
        "analytics": {
            "rating_distribution": rating_dist,
            "dish_averages": dish_averages,
            "most_reviewed": most_reviewed,
            "highest_rated": highest_rated,
            "lowest_rated": lowest_rated,
            "recent_feedback": recent_feedback,
        },
        "items": [
            {
                "id": r.id,
                "order_id": r.order_id,
                "customer_id": r.customer_id,
                "dish_id": r.dish_id,
                "dish_name": dish_map.get(r.dish_id, r.dish_id),
                "restaurant_name": rest.name if rest else rid,
                "customer_name": r.customer_name,
                "overall_rating": r.overall_rating,
                "taste_rating": r.taste_rating,
                "presentation_rating": r.presentation_rating,
                "portion_rating": r.portion_rating,
                "value_rating": r.value_rating,
                "recommended": r.recommended,
                "comment": r.comment,
                "photo_url": r.photo_url,
                "moderation_status": r.moderation_status,
                "moderated_by": r.moderated_by,
                "moderated_at": r.moderated_at.isoformat() if r.moderated_at else None,
                "moderation_history": r.moderation_history or [],
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in filtered
        ],
    }


@router.patch("/reviews/{review_id}/moderate")
@router.patch("/reviews/{review_id}/status")
def moderate_review(
    review_id: str,
    payload: ReviewModerationUpdate,
    user: AdminUser = Depends(require_permissions("reviews.moderate")),
    db: Session = Depends(get_db),
):
    review = db.query(DishReview).filter(DishReview.id == review_id, DishReview.restaurant_id == user.restaurant_id).first()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")

    old_status = review.moderation_status
    now_dt = datetime.now(timezone.utc)
    review.moderation_status = payload.moderation_status
    review.moderated_by = user.username
    review.moderated_at = now_dt
    history = list(review.moderation_history or [])
    history.append(
        {
            "status": payload.moderation_status,
            "at": now_dt.isoformat(),
            "by": user.username,
            "note": payload.note.strip(),
        }
    )
    review.moderation_history = history

    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action=f"review_{payload.moderation_status}",
        target_type="dish_review",
        target_id=review.id,
        details={"dish_id": review.dish_id, "from": old_status, "to": payload.moderation_status},
    )
    db.commit()
    from backend.services.rag_service import invalidate_rag_cache
    invalidate_rag_cache(user.restaurant_id)
    return {
        "id": review.id,
        "moderation_status": review.moderation_status,
        "moderated_by": review.moderated_by,
        "moderated_at": review.moderated_at.isoformat() if review.moderated_at else None,
        "moderation_history": review.moderation_history,
    }


@router.delete("/reviews/{review_id}")
def delete_admin_review(
    review_id: str,
    user: AdminUser = Depends(require_permissions("reviews.moderate")),
    db: Session = Depends(get_db),
):
    review = db.query(DishReview).filter(DishReview.id == review_id, DishReview.restaurant_id == user.restaurant_id).first()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")

    dish_id = review.dish_id
    db.delete(review)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="review_deleted",
        target_type="dish_review",
        target_id=review_id,
        details={"dish_id": dish_id},
    )
    db.commit()
    from backend.services.rag_service import invalidate_rag_cache
    invalidate_rag_cache(user.restaurant_id)
    return {"deleted": True, "id": review_id}


@router.get("/google-reviews")
def get_google_reviews_info(
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    rest = db.query(Restaurant).filter(Restaurant.id == user.restaurant_id).first()
    return {
        "restaurant_name": rest.name if rest else "",
        "google_review_url": rest.google_review_url if rest else None,
        "integration_connected": False,
        "notice": "Google Business Profile API sync is not connected in this environment. DishCheck never modifies or simulates Google reviews.",
    }


# ---------------------------------------------------------------------------
# 9 · Customer Management
# ---------------------------------------------------------------------------
@router.get("/customers")
def list_admin_customers(
    q: str = "",
    user: AdminUser = Depends(require_permissions("customers.read")),
    db: Session = Depends(get_db),
):
    rid = user.restaurant_id
    perms = resolve_user_permissions(user)
    can_pii = "customers.pii" in perms

    customers = db.query(Customer).filter(Customer.restaurant_id == rid).order_by(Customer.created_at.desc()).all()
    orders = db.query(Order).filter(Order.restaurant_id == rid).all()
    reviews = db.query(DishReview).filter(DishReview.restaurant_id == rid).all()

    orders_by_cust: dict[str, list[Order]] = {}
    for o in orders:
        if o.customer_id:
            orders_by_cust.setdefault(o.customer_id, []).append(o)

    revs_by_cust: dict[str, list[DishReview]] = {}
    for r in reviews:
        if r.customer_id:
            revs_by_cust.setdefault(r.customer_id, []).append(r)

    if q.strip():
        needle = q.strip().lower()
        customers = [c for c in customers if needle in c.name.lower() or (can_pii and needle in (c.phone or "").lower())]

    return {
        "can_view_pii": can_pii,
        "items": [
            {
                "id": c.id,
                "name": c.name,
                "phone": c.phone if can_pii else None,
                "email": c.email if can_pii else None,
                "consent_contact": c.consent_contact,
                "order_count": len(orders_by_cust.get(c.id, [])),
                "total_spent": float(sum((o.total_amount for o in orders_by_cust.get(c.id, []) if o.status != "cancelled"), Decimal("0.00"))),
                "review_count": len(revs_by_cust.get(c.id, [])),
                "recent_orders": [
                    {"id": o.id, "total_amount": float(o.total_amount), "status": o.status, "created_at": o.created_at.isoformat()}
                    for o in orders_by_cust.get(c.id, [])[:5]
                ],
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in customers
        ],
    }


# ---------------------------------------------------------------------------
# 10 · Inventory Management
# ---------------------------------------------------------------------------
def _stock_status(item: InventoryItem) -> str:
    if item.quantity <= 0:
        return "out_of_stock"
    if item.quantity <= item.low_stock_threshold:
        return "low_stock"
    return "in_stock"


@router.get("/inventory")
def list_inventory(
    user: AdminUser = Depends(require_permissions("inventory.read")),
    db: Session = Depends(get_db),
):
    rid = user.restaurant_id
    items = db.query(InventoryItem).filter(InventoryItem.restaurant_id == rid).order_by(InventoryItem.ingredient_name.asc()).all()
    dishes = {d.id: d for d in db.query(Dish).filter(Dish.restaurant_id == rid, Dish.is_archived.is_(False)).all()}
    return {
        "items": [
            {
                "id": it.id,
                "ingredient_name": it.ingredient_name,
                "quantity": float(it.quantity),
                "unit": it.unit,
                "low_stock_threshold": float(it.low_stock_threshold),
                "stock_status": _stock_status(it),
                "linked_dish_id": it.linked_dish_id,
                "linked_dish_name": dishes[it.linked_dish_id].name if it.linked_dish_id in dishes else None,
                "linked_dish_available": dishes[it.linked_dish_id].is_available if it.linked_dish_id in dishes else None,
                "updated_at": it.updated_at.isoformat() if it.updated_at else None,
            }
            for it in items
        ]
    }


@router.post("/inventory", status_code=201)
def create_inventory_item(
    payload: InventoryCreate,
    user: AdminUser = Depends(require_permissions("inventory.write")),
    db: Session = Depends(get_db),
):
    item = InventoryItem(
        restaurant_id=user.restaurant_id,
        ingredient_name=payload.ingredient_name.strip(),
        quantity=payload.quantity,
        unit=payload.unit.strip(),
        low_stock_threshold=payload.low_stock_threshold,
        linked_dish_id=payload.linked_dish_id or None,
    )
    db.add(item)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="inventory_created",
        target_type="inventory",
        target_id=item.ingredient_name,
        details={"quantity": float(item.quantity), "unit": item.unit},
    )
    db.commit()
    db.refresh(item)
    return {"id": item.id, "stock_status": _stock_status(item)}


@router.put("/inventory/{item_id}")
def update_inventory_item(
    item_id: str,
    payload: InventoryUpdate,
    user: AdminUser = Depends(require_permissions("inventory.write")),
    db: Session = Depends(get_db),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id, InventoryItem.restaurant_id == user.restaurant_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found.")

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(item, k, v)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="inventory_updated",
        target_type="inventory",
        target_id=item.id,
        details={"ingredient": item.ingredient_name, "quantity": float(item.quantity), "stock_status": _stock_status(item)},
    )
    db.commit()
    return {"id": item.id, "stock_status": _stock_status(item), "quantity": float(item.quantity)}


@router.delete("/inventory/{item_id}")
def delete_inventory_item(
    item_id: str,
    user: AdminUser = Depends(require_permissions("inventory.write")),
    db: Session = Depends(get_db),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id, InventoryItem.restaurant_id == user.restaurant_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found.")
    name = item.ingredient_name
    db.delete(item)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="inventory_deleted",
        target_type="inventory",
        target_id=item_id,
        details={"ingredient": name},
    )
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# 12 · Website Content & Storefront Settings
# ---------------------------------------------------------------------------
@router.get("/content")
def get_website_content(
    user: AdminUser = Depends(require_permissions("menu.read")),
    db: Session = Depends(get_db),
):
    rest = db.query(Restaurant).filter(Restaurant.id == user.restaurant_id).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    featured_ids = [
        d.id
        for d in db.query(Dish).filter(Dish.restaurant_id == rest.id, Dish.is_featured.is_(True), Dish.is_archived.is_(False)).all()
    ]
    return {
        "id": rest.id,
        "slug": rest.slug,
        "name": rest.name,
        "name_prefix": rest.name_prefix,
        "name_emphasis": rest.name_emphasis,
        "tagline": rest.tagline,
        "cuisine_type": rest.cuisine_type,
        "atmosphere": rest.atmosphere,
        "story": rest.story,
        "promo_banner": rest.promo_banner,
        "hero_config": rest.hero_config or {},
        "featured_dish_ids": featured_ids,
        "featured_categories": rest.featured_categories or [],
        "phone": rest.phone,
        "email": rest.email,
        "address": rest.address,
        "instagram": rest.instagram,
        "instagram_url": rest.instagram_url,
        "map_url": rest.map_url,
        "hours_summary": rest.hours_summary,
        "hours_detail": rest.hours_detail,
        "is_open_override": rest.is_open_override,
        "google_review_url": rest.google_review_url,
        "ordering_enabled": rest.ordering_enabled,
        "supports_cod": rest.supports_cod,
        "tax_rate": float(rest.tax_rate),
        "packaging_fee": float(rest.packaging_fee),
    }


@router.put("/content")
def update_website_content(
    payload: WebsiteContentUpdate,
    user: AdminUser = Depends(require_permissions("content.write")),
    db: Session = Depends(get_db),
):
    rest = db.query(Restaurant).filter(Restaurant.id == user.restaurant_id).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    updates = payload.model_dump(exclude_unset=True)
    featured_ids = updates.pop("featured_dish_ids", None)
    clear_override = updates.pop("clear_open_override", False)

    # Financial / operational settings gated by settings.write unless standard content fields
    settings_keys = {"ordering_enabled", "supports_cod", "tax_rate", "packaging_fee"}
    if any(k in updates for k in settings_keys):
        if "settings.write" not in resolve_user_permissions(user):
            raise HTTPException(status_code=403, detail="Only Super Admin may modify tax or ordering settings.")

    for k, v in updates.items():
        if k == "hero_config" and isinstance(v, dict):
            merged = dict(rest.hero_config or {})
            merged.update(v)
            rest.hero_config = merged
        else:
            setattr(rest, k, v)

    if clear_override:
        rest.is_open_override = None

    if featured_ids is not None:
        id_set = set(featured_ids)
        for dish in db.query(Dish).filter(Dish.restaurant_id == rest.id, Dish.is_archived.is_(False)).all():
            dish.is_featured = dish.id in id_set

    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="website_content_updated",
        target_type="restaurant",
        target_id=rest.id,
        details={"fields": sorted(updates.keys())},
    )
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# 13 & 16 · Staff & Permissions Management + Audit Logs
# ---------------------------------------------------------------------------
@router.get("/staff")
def list_staff(
    user: AdminUser = Depends(require_permissions("staff.manage")),
    db: Session = Depends(get_db),
):
    members = db.query(AdminUser).filter(AdminUser.restaurant_id == user.restaurant_id).order_by(AdminUser.created_at.asc()).all()
    return {
        "available_permissions": sorted(ROLE_PERMISSIONS["super_admin"]),
        "items": [
            {
                "id": m.id,
                "username": m.username,
                "email": m.email,
                "full_name": m.full_name,
                "role": m.role,
                "permissions": sorted(resolve_user_permissions(m)),
                "is_active": m.is_active,
                "last_login_at": m.last_login_at.isoformat() if m.last_login_at else None,
            }
            for m in members
        ],
    }


@router.post("/staff", status_code=201)
def create_staff_member(
    payload: StaffCreate,
    user: AdminUser = Depends(require_permissions("staff.manage")),
    db: Session = Depends(get_db),
):
    exists = (
        db.query(AdminUser)
        .filter((AdminUser.username == payload.username) | (AdminUser.email == payload.email.lower()))
        .first()
    )
    if exists:
        raise HTTPException(status_code=409, detail="Username or email already exists.")

    perms = payload.permissions if payload.permissions else sorted(ROLE_PERMISSIONS[payload.role])
    member = AdminUser(
        restaurant_id=user.restaurant_id,
        username=payload.username,
        email=payload.email.strip().lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        permissions=perms,
        is_active=True,
    )
    db.add(member)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="staff_created",
        target_type="admin_user",
        target_id=member.username,
        details={"role": member.role},
    )
    db.commit()
    db.refresh(member)
    return {"id": member.id, "username": member.username, "role": member.role}


@router.put("/staff/{member_id}")
def update_staff_member(
    member_id: str,
    payload: StaffUpdate,
    user: AdminUser = Depends(require_permissions("staff.manage")),
    db: Session = Depends(get_db),
):
    member = db.query(AdminUser).filter(AdminUser.id == member_id, AdminUser.restaurant_id == user.restaurant_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Staff member not found.")

    if payload.full_name is not None:
        member.full_name = payload.full_name.strip()
    if payload.role is not None:
        member.role = payload.role
        if payload.permissions is None:
            member.permissions = sorted(ROLE_PERMISSIONS[payload.role])
    if payload.permissions is not None:
        member.permissions = payload.permissions
    if payload.is_active is not None:
        if member.id == user.id and not payload.is_active:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own active session.")
        member.is_active = payload.is_active
    if payload.password:
        member.password_hash = hash_password(payload.password)

    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="staff_permissions_changed",
        target_type="admin_user",
        target_id=member.id,
        details={"username": member.username, "role": member.role, "is_active": member.is_active},
    )
    db.commit()
    return {"id": member.id, "role": member.role, "permissions": member.permissions, "is_active": member.is_active}


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(100, ge=1, le=500),
    user: AdminUser = Depends(require_permissions("audit.read")),
    db: Session = Depends(get_db),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.restaurant_id == user.restaurant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "items": [
            {
                "id": log.id,
                "admin_username": log.admin_username,
                "action": log.action,
                "target_type": log.target_type,
                "target_id": log.target_id,
                "details": log.details,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ]
    }
