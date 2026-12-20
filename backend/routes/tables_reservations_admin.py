"""Admin API routes for Table Management, QR Generation, Offline Reservations, Dining Sessions, Pre-orders, and Staff Ordering."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.audit import record_audit


def log_admin_action(db: Session, user: AdminUser, action: str, target_type: str, target_id: str, details: dict) -> None:
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )
from backend.auth import require_permissions
from backend.database import get_db
from backend.models import (
    AdminUser,
    Category,
    DiningSession,
    Dish,
    Order,
    OrderItem,
    Payment,
    Reservation,
    ReservationEvent,
    Restaurant,
    RestaurantTable,
)
from backend.schemas import OrderItemInput
from backend.services.payment_service import get_payment_service
from backend.services.qr_service import generate_qr_svg, new_qr_token
from backend.services.reservation_service import (
    _overlaps,
    _parse_slot_datetimes,
    compute_table_live_statuses,
    create_reservation,
    get_or_create_settings,
    start_dining_session,
)

router = APIRouter(prefix="/api/admin", tags=["Admin Table & Reservation Management"])


class TableCreate(BaseModel):
    table_number: str = Field(..., min_length=1, max_length=24)
    capacity: int = Field(default=4, ge=1, le=30)
    operational_status: str = Field(default="available", pattern="^(available|reserved|occupied|cleaning|blocked|inactive)$")
    is_active: bool = True
    notes: str = Field(default="", max_length=300)


class TableUpdate(BaseModel):
    table_number: str | None = Field(default=None, min_length=1, max_length=24)
    capacity: int | None = Field(default=None, ge=1, le=30)
    operational_status: str | None = Field(default=None, pattern="^(available|reserved|occupied|cleaning|blocked|inactive)$")
    is_active: bool | None = None
    notes: str | None = Field(default=None, max_length=300)


class ReservationSettingsUpdate(BaseModel):
    slot_interval_minutes: int | None = Field(default=None, ge=15, le=120)
    default_duration_minutes: int | None = Field(default=None, ge=30, le=240)
    min_notice_minutes: int | None = Field(default=None, ge=0, le=1440)
    max_advance_days: int | None = Field(default=None, ge=1, le=180)
    buffer_minutes: int | None = Field(default=None, ge=0, le=60)
    open_hour: int | None = Field(default=None, ge=0, le=23)
    close_hour: int | None = Field(default=None, ge=1, le=24)
    holidays_json: list[str] | None = None


class OfflineReservationCreate(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=140)
    customer_phone: str = Field(..., min_length=6, max_length=40)
    customer_email: str | None = Field(default=None, max_length=180)
    guest_count: int = Field(..., ge=1, le=30)
    reservation_date: str = Field(..., min_length=10, max_length=10)
    reservation_time: str = Field(..., min_length=5, max_length=5)
    table_id: str | None = None
    special_requests: str = Field(default="", max_length=500)
    source: str = Field(default="phone", pattern="^(phone|walk_in|staff|website)$")
    preorder_items: list[dict] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=100)


class ReservationStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(pending|confirmed|rejected|cancelled|completed|no_show)$")
    note: str = Field(default="", max_length=300)


class ReservationReassign(BaseModel):
    table_id: str | None = None
    reservation_date: str | None = Field(default=None, min_length=10, max_length=10)
    reservation_time: str | None = Field(default=None, min_length=5, max_length=5)
    note: str = Field(default="", max_length=300)


class ReservationCheckIn(BaseModel):
    table_id: str | None = None


class WalkInSessionCreate(BaseModel):
    table_id: str
    customer_name: str = Field(default="Walk-in Guest", max_length=140)
    guest_count: int = Field(default=2, ge=1, le=30)


class SessionCompleteRequest(BaseModel):
    next_table_status: str = Field(default="cleaning", pattern="^(available|cleaning)$")


class StaffOrderCreate(BaseModel):
    table_id: str | None = None
    dining_session_id: str | None = None
    customer_name: str = Field(default="Table Guest", max_length=140)
    payment_method: str = Field(default="pay_at_table", pattern="^(upi|card|netbanking|cod|pay_at_table)$")
    idempotency_key: str | None = Field(default=None, max_length=100)
    items: list[OrderItemInput] = Field(..., min_length=1)


# ---- Tables ----
@router.get("/tables")
def list_admin_tables(
    user: AdminUser = Depends(require_permissions("tables.read")),
    db: Session = Depends(get_db),
):
    items = compute_table_live_statuses(db, user.restaurant_id)
    summary = {
        "total": len(items),
        "available": sum(1 for t in items if t["computed_status"] == "available"),
        "reserved": sum(1 for t in items if t["computed_status"] == "reserved"),
        "occupied": sum(1 for t in items if t["computed_status"] == "occupied"),
        "cleaning": sum(1 for t in items if t["computed_status"] == "cleaning"),
        "blocked": sum(1 for t in items if t["computed_status"] == "blocked"),
        "inactive": sum(1 for t in items if t["computed_status"] == "inactive"),
    }
    return {"summary": summary, "items": items}


@router.post("/tables")
def create_admin_table(
    payload: TableCreate,
    user: AdminUser = Depends(require_permissions("tables.write")),
    db: Session = Depends(get_db),
):
    num = payload.table_number.strip().upper()
    dup = (
        db.query(RestaurantTable)
        .filter(RestaurantTable.restaurant_id == user.restaurant_id, RestaurantTable.table_number == num)
        .first()
    )
    if dup:
        raise HTTPException(status_code=409, detail=f"Table '{num}' already exists.")
    tbl = RestaurantTable(
        restaurant_id=user.restaurant_id,
        table_number=num,
        capacity=payload.capacity,
        operational_status=payload.operational_status,
        is_active=payload.is_active,
        qr_token=new_qr_token(),
        notes=payload.notes.strip(),
    )
    db.add(tbl)
    log_admin_action(db, user, "table.create", "restaurant_table", tbl.id, {"table_number": num, "capacity": payload.capacity})
    db.commit()
    db.refresh(tbl)
    return {"id": tbl.id, "table_number": tbl.table_number, "capacity": tbl.capacity, "qr_token": tbl.qr_token}


@router.patch("/tables/{table_id}")
def update_admin_table(
    table_id: str,
    payload: TableUpdate,
    user: AdminUser = Depends(require_permissions("tables.write")),
    db: Session = Depends(get_db),
):
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == table_id, RestaurantTable.restaurant_id == user.restaurant_id).first()
    if not tbl:
        raise HTTPException(status_code=404, detail="Table not found.")
    if payload.table_number is not None:
        num = payload.table_number.strip().upper()
        dup = (
            db.query(RestaurantTable)
            .filter(RestaurantTable.restaurant_id == user.restaurant_id, RestaurantTable.table_number == num, RestaurantTable.id != tbl.id)
            .first()
        )
        if dup:
            raise HTTPException(status_code=409, detail=f"Table '{num}' already exists.")
        tbl.table_number = num
    if payload.capacity is not None:
        tbl.capacity = payload.capacity
    if payload.operational_status is not None:
        tbl.operational_status = payload.operational_status
    if payload.is_active is not None:
        tbl.is_active = payload.is_active
        if not payload.is_active:
            tbl.operational_status = "inactive"
    if payload.notes is not None:
        tbl.notes = payload.notes.strip()
    log_admin_action(db, user, "table.update", "restaurant_table", tbl.id, payload.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True, "id": tbl.id}


@router.delete("/tables/{table_id}")
def delete_or_deactivate_table(
    table_id: str,
    user: AdminUser = Depends(require_permissions("tables.write")),
    db: Session = Depends(get_db),
):
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == table_id, RestaurantTable.restaurant_id == user.restaurant_id).first()
    if not tbl:
        raise HTTPException(status_code=404, detail="Table not found.")
    has_active_sess = db.query(DiningSession).filter(DiningSession.table_id == tbl.id, DiningSession.status == "active").first()
    if has_active_sess:
        raise HTTPException(status_code=409, detail="Cannot deactivate a table with an active dining session.")
    has_history = (
        db.query(Order).filter(Order.table_id == tbl.id).first()
        or db.query(Reservation).filter(Reservation.table_id == tbl.id).first()
        or db.query(DiningSession).filter(DiningSession.table_id == tbl.id).first()
    )
    if has_history:
        tbl.is_active = False
        tbl.operational_status = "inactive"
        log_admin_action(db, user, "table.deactivate", "restaurant_table", tbl.id, {"table_number": tbl.table_number})
        db.commit()
        return {"ok": True, "action": "deactivated"}
    db.delete(tbl)
    log_admin_action(db, user, "table.delete", "restaurant_table", table_id, {"table_number": tbl.table_number})
    db.commit()
    return {"ok": True, "action": "deleted"}


@router.post("/tables/{table_id}/regenerate-qr")
def regenerate_table_qr(
    table_id: str,
    user: AdminUser = Depends(require_permissions("tables.write")),
    db: Session = Depends(get_db),
):
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == table_id, RestaurantTable.restaurant_id == user.restaurant_id).first()
    if not tbl:
        raise HTTPException(status_code=404, detail="Table not found.")
    tbl.qr_token = new_qr_token()
    log_admin_action(db, user, "table.regenerate_qr", "restaurant_table", tbl.id, {})
    db.commit()
    return {"ok": True, "qr_token": tbl.qr_token}


@router.get("/tables/{table_id}/qr.svg")
def download_table_qr_svg(
    table_id: str,
    request: Request,
    user: AdminUser = Depends(require_permissions("tables.read")),
    db: Session = Depends(get_db),
):
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == table_id, RestaurantTable.restaurant_id == user.restaurant_id).first()
    if not tbl:
        raise HTTPException(status_code=404, detail="Table not found.")
    base_url = str(request.base_url).rstrip("/")
    qr_url = f"{base_url}/?qr={tbl.qr_token}"
    svg = generate_qr_svg(qr_url, label=f"SAFFRON & SPICE · TABLE {tbl.table_number}")
    return Response(content=svg, media_type="image/svg+xml")


# ---- Reservation Settings ----
@router.get("/reservation-settings")
def get_admin_reservation_settings(
    user: AdminUser = Depends(require_permissions("reservations.read")),
    db: Session = Depends(get_db),
):
    cfg = get_or_create_settings(db, user.restaurant_id)
    return {
        "timezone": cfg.timezone,
        "slot_interval_minutes": cfg.slot_interval_minutes,
        "default_duration_minutes": cfg.default_duration_minutes,
        "min_notice_minutes": cfg.min_notice_minutes,
        "max_advance_days": cfg.max_advance_days,
        "buffer_minutes": cfg.buffer_minutes,
        "open_hour": cfg.open_hour,
        "close_hour": cfg.close_hour,
        "holidays_json": cfg.holidays_json or [],
    }


@router.patch("/reservation-settings")
def update_admin_reservation_settings(
    payload: ReservationSettingsUpdate,
    user: AdminUser = Depends(require_permissions("tables.write")),
    db: Session = Depends(get_db),
):
    cfg = get_or_create_settings(db, user.restaurant_id)
    for field, val in payload.model_dump(exclude_none=True).items():
        setattr(cfg, field, val)
    log_admin_action(db, user, "reservation_settings.update", "reservation_settings", user.restaurant_id, payload.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


# ---- Reservations (Online + Offline) ----
def _serialize_admin_reservation(db: Session, r: Reservation, tbl_map: dict[str, RestaurantTable]) -> dict:
    tbl = tbl_map.get(r.table_id) if r.table_id else None
    subtotal = sum((it.line_total for it in r.items), Decimal("0.00"))
    return {
        "id": r.id,
        "reference_code": r.reference_code,
        "public_token": r.public_token,
        "customer_name": r.customer_name,
        "customer_phone": r.customer_phone,
        "customer_email": r.customer_email,
        "guest_count": r.guest_count,
        "reservation_date": r.reservation_date,
        "reservation_time": r.reservation_time,
        "duration_minutes": r.duration_minutes,
        "status": r.status,
        "source": r.source,
        "table_id": r.table_id,
        "table_number": tbl.table_number if tbl else None,
        "special_requests": r.special_requests,
        "has_preorder": r.has_preorder,
        "preorder_status": r.preorder_status,
        "preorder_subtotal": float(subtotal),
        "preorder_items": [
            {"dish_id": it.dish_id, "dish_name": it.dish_name_snapshot, "quantity": it.quantity, "line_total": float(it.line_total)}
            for it in r.items
        ],
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("/reservations")
def list_admin_reservations(
    date: str = Query(""),
    status: str = Query(""),
    source: str = Query(""),
    q: str = Query(""),
    user: AdminUser = Depends(require_permissions("reservations.read")),
    db: Session = Depends(get_db),
):
    query = db.query(Reservation).filter(Reservation.restaurant_id == user.restaurant_id)
    if date.strip():
        query = query.filter(Reservation.reservation_date == date.strip())
    if status.strip():
        query = query.filter(Reservation.status == status.strip())
    if source.strip():
        query = query.filter(Reservation.source == source.strip())
    rows = query.order_by(Reservation.reservation_date.asc(), Reservation.reservation_time.asc()).all()
    if q.strip():
        needle = q.strip().lower()
        rows = [
            r for r in rows
            if needle in r.reference_code.lower()
            or needle in r.customer_name.lower()
            or needle in r.customer_phone.lower()
        ]
    tbl_map = {t.id: t for t in db.query(RestaurantTable).filter(RestaurantTable.restaurant_id == user.restaurant_id).all()}
    return {"items": [_serialize_admin_reservation(db, r, tbl_map) for r in rows]}


@router.post("/reservations")
def create_offline_reservation(
    payload: OfflineReservationCreate,
    user: AdminUser = Depends(require_permissions("reservations.write")),
    db: Session = Depends(get_db),
):
    rest = db.query(Restaurant).filter(Restaurant.id == user.restaurant_id).first()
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
        preorder_items=payload.preorder_items,
        table_id=payload.table_id,
        source=payload.source,
        idempotency_key=payload.idempotency_key,
        actor_type="staff",
        actor_id=user.id,
    )
    log_admin_action(db, user, "reservation.create_offline", "reservation", res.id, {"source": payload.source, "ref": res.reference_code})
    db.commit()
    tbl_map = {t.id: t for t in db.query(RestaurantTable).filter(RestaurantTable.restaurant_id == user.restaurant_id).all()}
    return _serialize_admin_reservation(db, res, tbl_map)


@router.patch("/reservations/{reservation_id}/status")
def update_reservation_status(
    reservation_id: str,
    payload: ReservationStatusUpdate,
    user: AdminUser = Depends(require_permissions("reservations.write")),
    db: Session = Depends(get_db),
):
    res = db.query(Reservation).filter(Reservation.id == reservation_id, Reservation.restaurant_id == user.restaurant_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    prev = res.status
    res.status = payload.status
    if payload.status in ("cancelled", "rejected") and res.has_preorder:
        res.preorder_status = "cancelled"
    res.events.append(
        ReservationEvent(
            event_type=f"status_{payload.status}",
            from_status=prev,
            to_status=payload.status,
            actor_type="staff",
            actor_id=user.id,
            note=payload.note or f"Status changed to {payload.status}",
        )
    )
    log_admin_action(db, user, "reservation.status", "reservation", res.id, {"from": prev, "to": payload.status})
    db.commit()
    return {"ok": True, "status": res.status}


@router.patch("/reservations/{reservation_id}/reassign")
def reassign_reservation(
    reservation_id: str,
    payload: ReservationReassign,
    user: AdminUser = Depends(require_permissions("reservations.write")),
    db: Session = Depends(get_db),
):
    res = db.query(Reservation).filter(Reservation.id == reservation_id, Reservation.restaurant_id == user.restaurant_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    cfg = get_or_create_settings(db, user.restaurant_id)
    new_date = payload.reservation_date or res.reservation_date
    new_time = payload.reservation_time or res.reservation_time
    new_tid = payload.table_id or res.table_id
    _, s_utc, e_utc = _parse_slot_datetimes(new_date, new_time, res.duration_minutes, cfg.timezone)

    if new_tid:
        tbl = db.query(RestaurantTable).filter(RestaurantTable.id == new_tid, RestaurantTable.restaurant_id == user.restaurant_id).first()
        if not tbl or not tbl.is_active:
            raise HTTPException(status_code=404, detail="Target table not found or inactive.")
        if tbl.capacity < res.guest_count:
            raise HTTPException(status_code=409, detail=f"Table {tbl.table_number} seats {tbl.capacity}, below {res.guest_count} guests.")
        conflicts = db.query(Reservation).filter(
            Reservation.restaurant_id == user.restaurant_id,
            Reservation.table_id == new_tid,
            Reservation.reservation_date == new_date,
            Reservation.status.in_(("pending", "confirmed", "checked_in")),
            Reservation.id != res.id,
        ).all()
        if any(_overlaps(s_utc, e_utc, r.start_at_utc, r.end_at_utc, cfg.buffer_minutes) for r in conflicts):
            raise HTTPException(status_code=409, detail=f"Table {tbl.table_number} already has an overlapping reservation.")

    res.table_id = new_tid
    res.reservation_date = new_date
    res.reservation_time = new_time
    res.start_at_utc = s_utc
    res.end_at_utc = e_utc
    res.events.append(
        ReservationEvent(
            event_type="reassigned",
            from_status=res.status,
            to_status=res.status,
            actor_type="staff",
            actor_id=user.id,
            note=payload.note or f"Reassigned to {new_date} {new_time}",
        )
    )
    log_admin_action(db, user, "reservation.reassign", "reservation", res.id, {"table_id": new_tid, "date": new_date, "time": new_time})
    db.commit()
    return {"ok": True}


@router.post("/reservations/{reservation_id}/check-in")
def check_in_reservation(
    reservation_id: str,
    payload: ReservationCheckIn,
    user: AdminUser = Depends(require_permissions("reservations.write")),
    db: Session = Depends(get_db),
):
    res = db.query(Reservation).filter(Reservation.id == reservation_id, Reservation.restaurant_id == user.restaurant_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found.")
    if res.status in ("cancelled", "rejected", "no_show", "completed"):
        raise HTTPException(status_code=409, detail=f"Cannot check in reservation in status '{res.status}'.")
    tid = payload.table_id or res.table_id
    if not tid:
        raise HTTPException(status_code=400, detail="Please assign a table before checking in.")
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == tid, RestaurantTable.restaurant_id == user.restaurant_id).first()
    if not tbl:
        raise HTTPException(status_code=404, detail="Assigned table not found.")
    sess = start_dining_session(
        db,
        restaurant_id=user.restaurant_id,
        table=tbl,
        customer_name=res.customer_name,
        guest_count=res.guest_count,
        session_source="reservation",
        reservation=res,
        admin_id=user.id,
    )
    log_admin_action(db, user, "reservation.check_in", "reservation", res.id, {"table_number": tbl.table_number, "session_id": sess.id})
    db.commit()
    return {"ok": True, "dining_session_id": sess.id, "table_number": tbl.table_number, "table_pin": sess.table_pin}


@router.get("/preorders")
def list_admin_preorders(
    user: AdminUser = Depends(require_permissions("reservations.read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Reservation)
        .filter(Reservation.restaurant_id == user.restaurant_id, Reservation.has_preorder.is_(True))
        .order_by(Reservation.reservation_date.asc(), Reservation.reservation_time.asc())
        .all()
    )
    tbl_map = {t.id: t for t in db.query(RestaurantTable).filter(RestaurantTable.restaurant_id == user.restaurant_id).all()}
    return {"items": [_serialize_admin_reservation(db, r, tbl_map) for r in rows]}


# ---- Dining Sessions & Staff Walk-in Ordering ----
@router.get("/dining-sessions")
def list_admin_dining_sessions(
    status: str = Query("active"),
    user: AdminUser = Depends(require_permissions("tables.read")),
    db: Session = Depends(get_db),
):
    q = db.query(DiningSession).filter(DiningSession.restaurant_id == user.restaurant_id)
    if status:
        q = q.filter(DiningSession.status == status)
    sessions = q.order_by(DiningSession.checked_in_at.desc()).all()
    tbl_map = {t.id: t for t in db.query(RestaurantTable).filter(RestaurantTable.restaurant_id == user.restaurant_id).all()}
    return {
        "items": [
            {
                "id": s.id,
                "table_id": s.table_id,
                "table_number": tbl_map[s.table_id].table_number if s.table_id in tbl_map else "",
                "reservation_id": s.reservation_id,
                "customer_name": s.customer_name,
                "guest_count": s.guest_count,
                "session_source": s.session_source,
                "status": s.status,
                "table_pin": s.table_pin,
                "checked_in_at": s.checked_in_at.isoformat() if s.checked_in_at else None,
                "completed_at": s.completed_at.isoformat() if s.completed_at else None,
            }
            for s in sessions
        ]
    }


@router.post("/dining-sessions/walk-in")
def create_walkin_session(
    payload: WalkInSessionCreate,
    user: AdminUser = Depends(require_permissions("reservations.write")),
    db: Session = Depends(get_db),
):
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == payload.table_id, RestaurantTable.restaurant_id == user.restaurant_id).first()
    if not tbl:
        raise HTTPException(status_code=404, detail="Table not found.")
    sess = start_dining_session(
        db,
        restaurant_id=user.restaurant_id,
        table=tbl,
        customer_name=payload.customer_name,
        guest_count=payload.guest_count,
        session_source="walk_in",
        admin_id=user.id,
    )
    log_admin_action(db, user, "dining_session.walk_in", "dining_session", sess.id, {"table_number": tbl.table_number})
    db.commit()
    return {"id": sess.id, "table_number": tbl.table_number, "table_pin": sess.table_pin, "session_token": sess.session_token}


@router.post("/dining-sessions/{session_id}/complete")
def complete_dining_session(
    session_id: str,
    payload: SessionCompleteRequest,
    user: AdminUser = Depends(require_permissions("reservations.write")),
    db: Session = Depends(get_db),
):
    sess = db.query(DiningSession).filter(DiningSession.id == session_id, DiningSession.restaurant_id == user.restaurant_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Dining session not found.")
    sess.status = "completed"
    sess.completed_at = datetime.now(timezone.utc)
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == sess.table_id).first()
    if tbl:
        tbl.operational_status = payload.next_table_status
    if sess.reservation_id:
        res = db.query(Reservation).filter(Reservation.id == sess.reservation_id).first()
        if res and res.status == "checked_in":
            res.status = "completed"
            res.events.append(
                ReservationEvent(
                    event_type="completed",
                    from_status="checked_in",
                    to_status="completed",
                    actor_type="staff",
                    actor_id=user.id,
                    note="Dining session completed",
                )
            )
    log_admin_action(db, user, "dining_session.complete", "dining_session", sess.id, {"next_table_status": payload.next_table_status})
    db.commit()
    return {"ok": True}


@router.post("/orders")
def create_staff_table_order(
    payload: StaffOrderCreate,
    user: AdminUser = Depends(require_permissions("orders.update")),
    db: Session = Depends(get_db),
):
    """Create a staff-assisted walk-in or table order reusing authoritative Order & pricing logic."""
    if payload.idempotency_key:
        existing = db.query(Order).filter(Order.idempotency_key == payload.idempotency_key).first()
        if existing:
            return {"order_id": existing.id, "total_amount": float(existing.total_amount), "status": existing.status}

    rest = db.query(Restaurant).filter(Restaurant.id == user.restaurant_id).first()
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")

    sess: DiningSession | None = None
    tbl: RestaurantTable | None = None
    if payload.dining_session_id:
        sess = db.query(DiningSession).filter(DiningSession.id == payload.dining_session_id, DiningSession.restaurant_id == rest.id).first()
        if not sess:
            raise HTTPException(status_code=404, detail="Dining session not found.")
        tbl = db.query(RestaurantTable).filter(RestaurantTable.id == sess.table_id).first()
    elif payload.table_id:
        tbl = db.query(RestaurantTable).filter(RestaurantTable.id == payload.table_id, RestaurantTable.restaurant_id == rest.id).first()
        if not tbl:
            raise HTTPException(status_code=404, detail="Table not found.")
        sess = start_dining_session(
            db,
            restaurant_id=rest.id,
            table=tbl,
            customer_name=payload.customer_name,
            guest_count=tbl.capacity,
            session_source="walk_in",
            admin_id=user.id,
        )

    dish_ids = [it.dish_id for it in payload.items]
    dishes = db.query(Dish).filter(Dish.restaurant_id == rest.id, Dish.id.in_(dish_ids)).all()
    dish_map = {d.id: d for d in dishes}
    active_cats = {
        c.id for c in db.query(Category).filter(Category.restaurant_id == rest.id, Category.is_active.is_(True), Category.is_archived.is_(False)).all()
    }

    subtotal = Decimal("0.00")
    order_items: list[OrderItem] = []
    for item_in in payload.items:
        dish = dish_map.get(item_in.dish_id)
        if not dish or dish.is_archived or dish.category_id not in active_cats:
            raise HTTPException(status_code=404, detail=f"Dish '{item_in.dish_id}' is not on the active menu.")
        if not dish.is_available:
            raise HTTPException(status_code=409, detail=f"'{dish.name}' is currently unavailable.")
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

    tax_amount = (subtotal * rest.tax_rate).quantize(Decimal("0.01"))
    packaging_fee = Decimal("0.00") if tbl else (rest.packaging_fee if subtotal > 0 else Decimal("0.00"))
    total_amount = (subtotal + tax_amount + packaging_fee).quantize(Decimal("0.01"))

    order_id = f"DC-{datetime.now(timezone.utc).strftime('%y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    order = Order(
        id=order_id,
        restaurant_id=rest.id,
        customer_name=payload.customer_name.strip() or "Table Guest",
        table_number=tbl.table_number if tbl else "Walk-In",
        table_id=tbl.id if tbl else None,
        dining_session_id=sess.id if sess else None,
        order_source="staff_created",
        subtotal=subtotal,
        tax_amount=tax_amount,
        packaging_fee=packaging_fee,
        total_amount=total_amount,
        payment_method=payload.payment_method,
        payment_status="pending",
        status="accepted",
        status_history=[
            {
                "status": "accepted",
                "at": datetime.now(timezone.utc).isoformat(),
                "by": user.username,
                "note": "Created by restaurant staff",
            }
        ],
        idempotency_key=payload.idempotency_key,
    )
    db.add(order)
    db.flush()
    for oi in order_items:
        oi.order_id = order.id
        db.add(oi)
    payment = get_payment_service().create_initial_payment(order, payload.payment_method)
    db.add(payment)
    log_admin_action(db, user, "order.create_staff", "order", order.id, {"table_number": order.table_number, "total": float(total_amount)})
    db.commit()
    return {"order_id": order.id, "table_number": order.table_number, "dining_session_id": order.dining_session_id, "total_amount": float(total_amount), "status": order.status}


@router.get("/reservations/reports")
def get_reservation_reports(
    user: AdminUser = Depends(require_permissions("reservations.read")),
    db: Session = Depends(get_db),
):
    rows = db.query(Reservation).filter(Reservation.restaurant_id == user.restaurant_id).all()
    by_status: dict[str, int] = {}
    by_source: dict[str, int] = {}
    for r in rows:
        by_status[r.status] = by_status.get(r.status, 0) + 1
        by_source[r.source] = by_source.get(r.source, 0) + 1
    sessions = db.query(DiningSession).filter(DiningSession.restaurant_id == user.restaurant_id).all()
    orders = db.query(Order).filter(Order.restaurant_id == user.restaurant_id).all()
    by_order_source: dict[str, int] = {}
    for o in orders:
        src = getattr(o, "order_source", "customer_website") or "customer_website"
        by_order_source[src] = by_order_source.get(src, 0) + 1
    return {
        "total_reservations": len(rows),
        "by_status": by_status,
        "by_source": by_source,
        "total_dining_sessions": len(sessions),
        "active_dining_sessions": sum(1 for s in sessions if s.status == "active"),
        "orders_by_source": by_order_source,
    }
