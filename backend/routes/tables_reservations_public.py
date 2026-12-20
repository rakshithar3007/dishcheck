"""Public customer API routes for Table Reservations, Pre-Ordering, QR Table Verification, and Dining Session Orders."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    DiningSession,
    Order,
    Reservation,
    ReservationEvent,
    Restaurant,
    RestaurantTable,
)
from backend.services.reservation_service import (
    _build_preorder_items,
    _overlaps,
    _parse_slot_datetimes,
    compute_available_slots,
    get_or_create_settings,
    resolve_restaurant,
    serialize_reservation_public,
    start_dining_session,
    create_reservation,
)

router = APIRouter(prefix="/api/v1", tags=["Public Table & Reservation API"])


class PreorderItemIn(BaseModel):
    dish_id: str
    quantity: int = Field(ge=1, le=25)
    notes: str = Field(default="", max_length=300)


class PublicReservationCreate(BaseModel):
    restaurant_slug: str = "mr-biriyaniwala"
    reservation_date: str = Field(..., min_length=10, max_length=10)
    reservation_time: str = Field(..., min_length=5, max_length=5)
    guest_count: int = Field(..., ge=1, le=30)
    customer_name: str = Field(..., min_length=1, max_length=140)
    customer_phone: str = Field(..., min_length=6, max_length=40)
    customer_email: str | None = Field(default=None, max_length=180)
    special_requests: str = Field(default="", max_length=500)
    preorder_items: list[PreorderItemIn] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=100)


class PublicReservationCancel(BaseModel):
    reason: str = Field(default="Cancelled by customer", max_length=300)


class PublicReservationModify(BaseModel):
    reservation_date: str | None = Field(default=None, min_length=10, max_length=10)
    reservation_time: str | None = Field(default=None, min_length=5, max_length=5)
    guest_count: int | None = Field(default=None, ge=1, le=30)
    special_requests: str | None = Field(default=None, max_length=500)
    preorder_items: list[PreorderItemIn] | None = None


class VerifyTableNumberRequest(BaseModel):
    restaurant_slug: str = "mr-biriyaniwala"
    table_number: str = Field(..., min_length=1, max_length=24)
    table_pin: str | None = Field(default=None, max_length=12)
    customer_name: str = Field(default="Table Guest", max_length=140)


@router.get("/reservations/availability")
def get_reservation_availability(
    date: str = Query(..., min_length=10, max_length=10),
    guests: int = Query(2, ge=1, le=30),
    restaurant_slug: str = Query("mr-biriyaniwala"),
    db: Session = Depends(get_db),
):
    rest = resolve_restaurant(db, restaurant_slug)
    return compute_available_slots(db, rest.id, date, guests)


@router.post("/reservations")
def create_public_reservation(payload: PublicReservationCreate, db: Session = Depends(get_db)):
    rest = resolve_restaurant(db, payload.restaurant_slug)
    res = create_reservation(
        db,
        rest,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        customer_email=payload.customer_email,
        guest_count=payload.guest_count,
        reservation_date=payload.reservation_date,
        reservation_time=payload.reservation_time,
        special_requests=payload.special_requests,
        preorder_items=[it.model_dump() for it in payload.preorder_items],
        source="website",
        idempotency_key=payload.idempotency_key,
        actor_type="customer",
    )
    return serialize_reservation_public(db, res)


@router.get("/reservations/confirmation/{public_token}")
def get_public_reservation_confirmation(public_token: str, db: Session = Depends(get_db)):
    res = db.query(Reservation).filter(Reservation.public_token == public_token).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    return serialize_reservation_public(db, res)


@router.post("/reservations/confirmation/{public_token}/cancel")
def cancel_public_reservation(public_token: str, payload: PublicReservationCancel, db: Session = Depends(get_db)):
    res = db.query(Reservation).filter(Reservation.public_token == public_token).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    if res.status not in ("pending", "confirmed"):
        raise HTTPException(status_code=409, detail=f"Cannot cancel a reservation with status '{res.status}'.")
    prev = res.status
    res.status = "cancelled"
    if res.has_preorder:
        res.preorder_status = "cancelled"
    res.events.append(
        ReservationEvent(
            event_type="cancelled",
            from_status=prev,
            to_status="cancelled",
            actor_type="customer",
            note=payload.reason or "Cancelled by customer",
        )
    )
    db.commit()
    db.refresh(res)
    return serialize_reservation_public(db, res)


@router.patch("/reservations/confirmation/{public_token}")
def modify_public_reservation(public_token: str, payload: PublicReservationModify, db: Session = Depends(get_db)):
    res = db.query(Reservation).filter(Reservation.public_token == public_token).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    if res.status not in ("pending", "confirmed"):
        raise HTTPException(status_code=409, detail=f"Reservation in status '{res.status}' cannot be modified.")

    new_date = payload.reservation_date or res.reservation_date
    new_time = payload.reservation_time or res.reservation_time
    new_guests = payload.guest_count if payload.guest_count is not None else res.guest_count

    if (
        new_date != res.reservation_date
        or new_time != res.reservation_time
        or new_guests != res.guest_count
    ):
        cfg = get_or_create_settings(db, res.restaurant_id)
        if new_date in (cfg.holidays_json or []):
            raise HTTPException(status_code=409, detail="The restaurant is closed for reservations on that date.")
        _, s_utc, e_utc = _parse_slot_datetimes(new_date, new_time, res.duration_minutes, cfg.timezone)
        cands = (
            db.query(RestaurantTable)
            .filter(
                RestaurantTable.restaurant_id == res.restaurant_id,
                RestaurantTable.is_active.is_(True),
                RestaurantTable.operational_status.notin_(("blocked", "inactive")),
                RestaurantTable.capacity >= new_guests,
            )
            .order_by(RestaurantTable.capacity.asc(), RestaurantTable.table_number.asc())
            .all()
        )
        # Prefer keeping existing table if suitable and free
        cands.sort(key=lambda t: (0 if t.id == res.table_id else 1, t.capacity, t.table_number))
        others = db.query(Reservation).filter(
            Reservation.restaurant_id == res.restaurant_id,
            Reservation.reservation_date == new_date,
            Reservation.status.in_(("pending", "confirmed", "checked_in")),
            Reservation.id != res.id,
        ).all()
        chosen = next(
            (t for t in cands if not any(r.table_id == t.id and _overlaps(s_utc, e_utc, r.start_at_utc, r.end_at_utc, cfg.buffer_minutes) for r in others)),
            None,
        )
        if not chosen:
            raise HTTPException(status_code=409, detail="No table available for the selected date, time, and guest count.")
        res.table_id = chosen.id
        res.reservation_date = new_date
        res.reservation_time = new_time
        res.start_at_utc = s_utc
        res.end_at_utc = e_utc
        res.guest_count = new_guests

    if payload.special_requests is not None:
        res.special_requests = payload.special_requests.strip()

    if payload.preorder_items is not None:
        items, _ = _build_preorder_items(db, res.restaurant_id, [it.model_dump() for it in payload.preorder_items])
        res.items.clear()
        db.flush()
        for it in items:
            res.items.append(it)
        res.has_preorder = len(items) > 0
        res.preorder_status = "modified" if len(items) > 0 else "none"

    res.events.append(
        ReservationEvent(
            event_type="modified",
            from_status=res.status,
            to_status=res.status,
            actor_type="customer",
            note="Reservation updated by customer",
        )
    )
    db.commit()
    db.refresh(res)
    return serialize_reservation_public(db, res)


@router.get("/tables/qr/{qr_token}")
def resolve_table_qr(qr_token: str, db: Session = Depends(get_db)):
    tbl = db.query(RestaurantTable).filter(RestaurantTable.qr_token == qr_token).first()
    if not tbl or not tbl.is_active or tbl.operational_status in ("blocked", "inactive"):
        raise HTTPException(status_code=404, detail="Invalid or inactive table QR code.")

    rest = db.query(Restaurant).filter(Restaurant.id == tbl.restaurant_id).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    sess = (
        db.query(DiningSession)
        .filter(DiningSession.table_id == tbl.id, DiningSession.status == "active")
        .first()
    )
    if not sess:
        sess = start_dining_session(
            db,
            restaurant_id=rest.id,
            table=tbl,
            customer_name=f"Table {tbl.table_number} Guest",
            guest_count=tbl.capacity,
            session_source="qr",
        )

    orders = (
        db.query(Order)
        .filter(Order.dining_session_id == sess.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    return {
        "restaurant_id": rest.id,
        "restaurant_slug": rest.slug,
        "restaurant_name": rest.name,
        "table_id": tbl.id,
        "table_number": tbl.table_number,
        "capacity": tbl.capacity,
        "qr_token": tbl.qr_token,
        "dining_session_id": sess.id,
        "dining_session_token": sess.session_token,
        "session_status": sess.status,
        "orders": [
            {
                "id": o.id,
                "status": o.status,
                "total_amount": float(o.total_amount),
                "payment_status": o.payment_status,
                "order_source": o.order_source,
                "created_at": o.created_at.isoformat() if o.created_at else None,
            }
            for o in orders
        ],
    }


@router.post("/tables/verify-number")
def verify_manual_table_number(payload: VerifyTableNumberRequest, db: Session = Depends(get_db)):
    rest = resolve_restaurant(db, payload.restaurant_slug)
    tbl = (
        db.query(RestaurantTable)
        .filter(
            RestaurantTable.restaurant_id == rest.id,
            RestaurantTable.table_number == payload.table_number.strip().upper(),
        )
        .first()
    )
    if not tbl or not tbl.is_active or tbl.operational_status in ("blocked", "inactive"):
        raise HTTPException(status_code=404, detail="Table number not found or currently inactive.")

    active_sess = (
        db.query(DiningSession)
        .filter(DiningSession.table_id == tbl.id, DiningSession.status == "active")
        .first()
    )
    if active_sess:
        if not payload.table_pin or payload.table_pin.strip() != active_sess.table_pin:
            raise HTTPException(
                status_code=403,
                detail="This table has an active dining session. Please scan the table QR code or enter the 4-digit table PIN provided by staff.",
            )
        sess = active_sess
    else:
        if tbl.operational_status == "cleaning":
            raise HTTPException(status_code=409, detail=f"Table {tbl.table_number} is currently being prepared. Please ask staff.")
        sess = start_dining_session(
            db,
            restaurant_id=rest.id,
            table=tbl,
            customer_name=payload.customer_name or f"Table {tbl.table_number} Guest",
            guest_count=tbl.capacity,
            session_source="manual_table",
        )

    return {
        "restaurant_id": rest.id,
        "restaurant_slug": rest.slug,
        "restaurant_name": rest.name,
        "table_id": tbl.id,
        "table_number": tbl.table_number,
        "dining_session_id": sess.id,
        "dining_session_token": sess.session_token,
        "table_pin": sess.table_pin,
    }


@router.get("/dining-sessions/{session_token}/orders")
def get_dining_session_orders(session_token: str, db: Session = Depends(get_db)):
    sess = db.query(DiningSession).filter(DiningSession.session_token == session_token).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Dining session not found.")
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == sess.table_id).first()
    orders = (
        db.query(Order)
        .filter(Order.dining_session_id == sess.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    return {
        "dining_session_id": sess.id,
        "table_number": tbl.table_number if tbl else "",
        "status": sess.status,
        "orders": [
            {
                "id": o.id,
                "status": o.status,
                "payment_status": o.payment_status,
                "total_amount": float(o.total_amount),
                "order_source": o.order_source,
                "items": [
                    {"name": it.dish_name_snapshot, "quantity": it.quantity, "line_total": float(it.line_total)}
                    for it in o.items
                ],
                "created_at": o.created_at.isoformat() if o.created_at else None,
            }
            for o in orders
        ],
    }
