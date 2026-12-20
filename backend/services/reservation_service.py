"""Reservation, availability, pre-ordering, and dining-session domain logic for DishCheck."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import secrets
import threading
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.models import (
    Category,
    DiningSession,
    Dish,
    Order,
    Reservation,
    ReservationEvent,
    ReservationItem,
    ReservationSettings,
    Restaurant,
    RestaurantTable,
)

ACTIVE_RESERVATION_STATUSES = ("pending", "confirmed", "checked_in")
BLOCKING_TABLE_STATUSES = ("blocked", "inactive")
_BOOKING_LOCK = threading.RLock()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def resolve_restaurant(db: Session, restaurant_id_or_slug: str) -> Restaurant:
    rest = (
        db.query(Restaurant)
        .filter((Restaurant.id == restaurant_id_or_slug) | (Restaurant.slug == restaurant_id_or_slug))
        .first()
    )
    if not rest:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    return rest


def get_or_create_settings(db: Session, restaurant_id: str) -> ReservationSettings:
    cfg = db.query(ReservationSettings).filter(ReservationSettings.restaurant_id == restaurant_id).first()
    if cfg:
        return cfg
    cfg = ReservationSettings(restaurant_id=restaurant_id, timezone="Asia/Kolkata")
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return cfg


def _parse_slot_datetimes(
    date_str: str,
    time_str: str,
    duration_minutes: int,
    tz_name: str = "Asia/Kolkata",
) -> tuple[datetime, datetime, datetime]:
    try:
        tz = ZoneInfo(tz_name or "Asia/Kolkata")
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    try:
        local_dt = datetime.strptime(f"{date_str.strip()} {time_str.strip()}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid reservation date or time format (use YYYY-MM-DD and HH:MM).") from exc
    start_utc = local_dt.astimezone(timezone.utc)
    end_utc = start_utc + timedelta(minutes=duration_minutes)
    return local_dt, start_utc, end_utc


def _overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime, buffer_min: int) -> bool:
    buf = timedelta(minutes=max(0, buffer_min))
    return (a_start - buf) < b_end and (a_end + buf) > b_start


def compute_table_live_statuses(db: Session, restaurant_id: str) -> list[dict[str, Any]]:
    """Compute operational status for every table using active dining sessions and imminent reservations."""
    cfg = get_or_create_settings(db, restaurant_id)
    tables = (
        db.query(RestaurantTable)
        .filter(RestaurantTable.restaurant_id == restaurant_id)
        .order_by(RestaurantTable.table_number.asc())
        .all()
    )
    active_sessions = (
        db.query(DiningSession)
        .filter(DiningSession.restaurant_id == restaurant_id, DiningSession.status == "active")
        .all()
    )
    sess_by_table = {s.table_id: s for s in active_sessions}

    now_utc = _utcnow()
    window_end = now_utc + timedelta(minutes=cfg.default_duration_minutes)
    imminent_res = (
        db.query(Reservation)
        .filter(
            Reservation.restaurant_id == restaurant_id,
            Reservation.status.in_(("confirmed", "pending")),
            Reservation.table_id.isnot(None),
        )
        .all()
    )
    res_by_table: dict[str, Reservation] = {}
    for r in imminent_res:
        rs = _aware(r.start_at_utc)
        re_ = _aware(r.end_at_utc)
        if rs and re_ and rs <= window_end and re_ >= now_utc:
            res_by_table[r.table_id] = r

    out = []
    for t in tables:
        active_sess = sess_by_table.get(t.id)
        imminent = res_by_table.get(t.id)
        if not t.is_active or t.operational_status == "inactive":
            computed = "inactive"
        elif t.operational_status == "blocked":
            computed = "blocked"
        elif active_sess:
            computed = "occupied"
        elif t.operational_status == "cleaning":
            computed = "cleaning"
        elif imminent:
            computed = "reserved"
        else:
            computed = "available"
        out.append(
            {
                "id": t.id,
                "restaurant_id": t.restaurant_id,
                "table_number": t.table_number,
                "capacity": t.capacity,
                "operational_status": t.operational_status,
                "computed_status": computed,
                "is_active": t.is_active,
                "qr_token": t.qr_token,
                "notes": t.notes,
                "active_session": (
                    {
                        "id": active_sess.id,
                        "customer_name": active_sess.customer_name,
                        "guest_count": active_sess.guest_count,
                        "session_source": active_sess.session_source,
                        "table_pin": active_sess.table_pin,
                        "checked_in_at": active_sess.checked_in_at.isoformat() if active_sess.checked_in_at else None,
                    }
                    if active_sess
                    else None
                ),
                "imminent_reservation": (
                    {
                        "id": imminent.id,
                        "reference_code": imminent.reference_code,
                        "customer_name": imminent.customer_name,
                        "reservation_time": imminent.reservation_time,
                        "guest_count": imminent.guest_count,
                    }
                    if imminent
                    else None
                ),
            }
        )
    return out


def compute_available_slots(
    db: Session,
    restaurant_id: str,
    date_str: str,
    guest_count: int,
) -> dict[str, Any]:
    cfg = get_or_create_settings(db, restaurant_id)
    tz = ZoneInfo(cfg.timezone or "Asia/Kolkata")
    now_local = _utcnow().astimezone(tz)

    try:
        target_date = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid date format (expected YYYY-MM-DD).") from exc

    if guest_count < 1 or guest_count > 30:
        raise HTTPException(status_code=422, detail="Guest count must be between 1 and 30.")

    if target_date < now_local.date():
        return {"date": date_str, "timezone": cfg.timezone, "closed": True, "reason": "Past dates cannot be booked.", "slots": []}
    if (target_date - now_local.date()).days > cfg.max_advance_days:
        return {"date": date_str, "timezone": cfg.timezone, "closed": True, "reason": f"Bookings are open up to {cfg.max_advance_days} days in advance.", "slots": []}
    if date_str in (cfg.holidays_json or []):
        return {"date": date_str, "timezone": cfg.timezone, "closed": True, "reason": "The restaurant is closed for reservations on this date.", "slots": []}

    suitable_tables = (
        db.query(RestaurantTable)
        .filter(
            RestaurantTable.restaurant_id == restaurant_id,
            RestaurantTable.is_active.is_(True),
            RestaurantTable.operational_status.notin_(BLOCKING_TABLE_STATUSES),
            RestaurantTable.capacity >= guest_count,
        )
        .order_by(RestaurantTable.capacity.asc(), RestaurantTable.table_number.asc())
        .all()
    )

    existing_res = (
        db.query(Reservation)
        .filter(
            Reservation.restaurant_id == restaurant_id,
            Reservation.reservation_date == date_str,
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
        )
        .all()
    )
    active_sessions = (
        db.query(DiningSession)
        .filter(DiningSession.restaurant_id == restaurant_id, DiningSession.status == "active")
        .all()
    )
    occupied_table_ids_now = {s.table_id for s in active_sessions}

    slots: list[dict[str, Any]] = []
    start_min = cfg.open_hour * 60
    end_min = max(start_min + 60, cfg.close_hour * 60 - cfg.default_duration_minutes)
    step = max(15, cfg.slot_interval_minutes)
    min_notice_cutoff = now_local + timedelta(minutes=cfg.min_notice_minutes)

    cur_min = start_min
    while cur_min <= end_min:
        hh, mm = divmod(cur_min, 60)
        t_str = f"{hh:02d}:{mm:02d}"
        slot_local = datetime(target_date.year, target_date.month, target_date.day, hh, mm, tzinfo=tz)
        slot_start_utc = slot_local.astimezone(timezone.utc)
        slot_end_utc = slot_start_utc + timedelta(minutes=cfg.default_duration_minutes)

        if slot_local < min_notice_cutoff:
            cur_min += step
            continue

        free_tables = []
        for tbl in suitable_tables:
            if target_date == now_local.date() and tbl.id in occupied_table_ids_now and slot_local <= now_local + timedelta(minutes=cfg.default_duration_minutes):
                continue
            busy = any(
                r.table_id == tbl.id
                and _overlaps(slot_start_utc, slot_end_utc, _aware(r.start_at_utc), _aware(r.end_at_utc), cfg.buffer_minutes)
                for r in existing_res
            )
            if not busy:
                free_tables.append(tbl)

        slots.append(
            {
                "time": t_str,
                "label": slot_local.strftime("%I:%M %p").lstrip("0"),
                "available": len(free_tables) > 0,
                "available_tables": len(free_tables),
            }
        )
        cur_min += step

    no_slots_reason = (
        "All booking slots for today have passed. Please select tomorrow or a future date."
        if target_date == now_local.date() and not slots
        else "No tables available for the selected guest count on this date."
    )
    return {
        "date": date_str,
        "timezone": cfg.timezone,
        "closed": False,
        "reason": "" if any(s["available"] for s in slots) else no_slots_reason,
        "slots": slots,
    }


def _build_preorder_items(db: Session, restaurant_id: str, raw_items: list[dict[str, Any]]) -> tuple[list[ReservationItem], Decimal]:
    if not raw_items:
        return [], Decimal("0.00")
    dish_ids = [str(it.get("dish_id") or "") for it in raw_items if it.get("dish_id")]
    active_cats = {
        c.id
        for c in db.query(Category)
        .filter(Category.restaurant_id == restaurant_id, Category.is_active.is_(True), Category.is_archived.is_(False))
        .all()
    }
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id, Dish.id.in_(dish_ids)).all()
    dish_map = {d.id: d for d in dishes}

    items: list[ReservationItem] = []
    subtotal = Decimal("0.00")
    for raw in raw_items:
        did = str(raw.get("dish_id") or "")
        qty = int(raw.get("quantity") or 0)
        if qty < 1 or qty > 25:
            raise HTTPException(status_code=422, detail="Pre-order item quantity must be between 1 and 25.")
        dish = dish_map.get(did)
        if not dish or dish.is_archived or dish.category_id not in active_cats:
            raise HTTPException(status_code=404, detail=f"Dish '{did}' is no longer on the active menu.")
        if not dish.is_available:
            raise HTTPException(status_code=409, detail=f"'{dish.name}' is currently unavailable for pre-order.")
        line_total = (dish.price * qty).quantize(Decimal("0.01"))
        subtotal += line_total
        items.append(
            ReservationItem(
                dish_id=dish.id,
                dish_name_snapshot=dish.name,
                unit_price_snapshot=dish.price,
                quantity=qty,
                line_total=line_total,
                notes=str(raw.get("notes") or "")[:300],
            )
        )
    return items, subtotal


def create_reservation(
    db: Session,
    restaurant: Restaurant,
    *,
    customer_name: str,
    customer_phone: str,
    customer_email: str | None,
    guest_count: int,
    reservation_date: str,
    reservation_time: str,
    special_requests: str = "",
    preorder_items: list[dict[str, Any]] | None = None,
    table_id: str | None = None,
    source: str = "website",
    idempotency_key: str | None = None,
    actor_type: str = "customer",
    actor_id: str | None = None,
) -> Reservation:
    if idempotency_key:
        existing = db.query(Reservation).filter(Reservation.idempotency_key == idempotency_key).first()
        if existing:
            return existing

    cfg = get_or_create_settings(db, restaurant.id)
    local_dt, start_utc, end_utc = _parse_slot_datetimes(
        reservation_date,
        reservation_time,
        cfg.default_duration_minutes,
        cfg.timezone,
    )
    now_local = _utcnow().astimezone(ZoneInfo(cfg.timezone or "Asia/Kolkata"))
    if source == "website":
        if reservation_date in (cfg.holidays_json or []):
            raise HTTPException(status_code=409, detail="The restaurant is closed for reservations on this date.")
        if local_dt < now_local + timedelta(minutes=cfg.min_notice_minutes):
            raise HTTPException(status_code=409, detail=f"Reservations require at least {cfg.min_notice_minutes} minutes notice.")
        if (local_dt.date() - now_local.date()).days > cfg.max_advance_days:
            raise HTTPException(status_code=409, detail=f"Bookings are open up to {cfg.max_advance_days} days in advance.")

    # Concurrency-safe table locking (RLock serializes in-process/SQLite; FOR UPDATE serializes PostgreSQL)
    with _BOOKING_LOCK:
        q_tables = db.query(RestaurantTable).filter(
            RestaurantTable.restaurant_id == restaurant.id,
            RestaurantTable.is_active.is_(True),
            RestaurantTable.operational_status.notin_(BLOCKING_TABLE_STATUSES),
        )
        if table_id:
            q_tables = q_tables.filter(RestaurantTable.id == table_id)
        else:
            q_tables = q_tables.filter(RestaurantTable.capacity >= guest_count).order_by(
                RestaurantTable.capacity.asc(), RestaurantTable.table_number.asc()
            )
        if db.bind and db.bind.dialect.name == "postgresql":
            q_tables = q_tables.with_for_update()

        candidates = q_tables.all()
        if not candidates:
            raise HTTPException(status_code=409, detail="No suitable table is available for this party size.")
        if table_id and candidates[0].capacity < guest_count:
            raise HTTPException(status_code=409, detail=f"Table {candidates[0].table_number} seats {candidates[0].capacity}, which is below {guest_count} guests.")

        existing_res = (
            db.query(Reservation)
            .filter(
                Reservation.restaurant_id == restaurant.id,
                Reservation.reservation_date == reservation_date,
                Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            )
            .all()
        )

        chosen_table: RestaurantTable | None = None
        for tbl in candidates:
            busy = any(
                r.table_id == tbl.id
                and _overlaps(start_utc, end_utc, _aware(r.start_at_utc), _aware(r.end_at_utc), cfg.buffer_minutes)
                for r in existing_res
            )
            if not busy:
                chosen_table = tbl
                break

        if not chosen_table:
            raise HTTPException(status_code=409, detail="Selected time slot is no longer available. Please choose another time.")

        items, _ = _build_preorder_items(db, restaurant.id, preorder_items or [])
        has_preorder = len(items) > 0

        ref_code = f"RES-{secrets.token_hex(3).upper()}"
        while db.query(Reservation).filter(Reservation.reference_code == ref_code).first():
            ref_code = f"RES-{secrets.token_hex(3).upper()}"

        res = Reservation(
            restaurant_id=restaurant.id,
            table_id=chosen_table.id,
            reference_code=ref_code,
            public_token=secrets.token_urlsafe(24),
            customer_name=customer_name.strip(),
            customer_phone=customer_phone.strip(),
            customer_email=customer_email.strip() if customer_email else None,
            guest_count=guest_count,
            reservation_date=reservation_date.strip(),
            reservation_time=reservation_time.strip(),
            duration_minutes=cfg.default_duration_minutes,
            start_at_utc=start_utc,
            end_at_utc=end_utc,
            status="confirmed",
            source=source,
            special_requests=(special_requests or "").strip(),
            has_preorder=has_preorder,
            preorder_status="pending" if has_preorder else "none",
            idempotency_key=idempotency_key,
            created_by_admin_id=actor_id if actor_type == "staff" else None,
        )
        for it in items:
            res.items.append(it)
        res.events.append(
            ReservationEvent(
                event_type="created",
                from_status=None,
                to_status="confirmed",
                actor_type=actor_type,
                actor_id=actor_id,
                note=f"Booked via {source}" + (" with food pre-order" if has_preorder else ""),
            )
        )
        db.add(res)
        db.commit()
        db.refresh(res)
        return res


def serialize_reservation_public(db: Session, res: Reservation) -> dict[str, Any]:
    rest = db.query(Restaurant).filter(Restaurant.id == res.restaurant_id).first()
    tbl = db.query(RestaurantTable).filter(RestaurantTable.id == res.table_id).first() if res.table_id else None
    subtotal = sum((it.line_total for it in res.items), Decimal("0.00"))
    return {
        "reference_code": res.reference_code,
        "public_token": res.public_token,
        "restaurant_name": rest.name if rest else "Saffron & Spice",
        "restaurant_phone": rest.phone if rest else "",
        "restaurant_address": rest.address if rest else "",
        "customer_name": res.customer_name,
        "guest_count": res.guest_count,
        "reservation_date": res.reservation_date,
        "reservation_time": res.reservation_time,
        "duration_minutes": res.duration_minutes,
        "status": res.status,
        "assigned_table": tbl.table_number if tbl else None,
        "special_requests": res.special_requests,
        "has_preorder": res.has_preorder,
        "preorder_status": res.preorder_status,
        "preorder_subtotal": float(subtotal),
        "preorder_items": [
            {
                "dish_id": it.dish_id,
                "dish_name": it.dish_name_snapshot,
                "unit_price": float(it.unit_price_snapshot),
                "quantity": it.quantity,
                "line_total": float(it.line_total),
                "notes": it.notes,
            }
            for it in res.items
        ],
        "can_cancel": res.status in ("pending", "confirmed"),
        "can_modify": res.status in ("pending", "confirmed"),
        "confirmation_path": f"/reservation/confirmation/{res.public_token}",
        "created_at": res.created_at.isoformat() if res.created_at else None,
    }


def start_dining_session(
    db: Session,
    *,
    restaurant_id: str,
    table: RestaurantTable,
    customer_name: str = "Table Guest",
    guest_count: int = 2,
    session_source: str = "walk_in",
    reservation: Reservation | None = None,
    admin_id: str | None = None,
) -> DiningSession:
    if not table.is_active or table.operational_status in BLOCKING_TABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Table {table.table_number} is currently {table.operational_status}.")

    existing = (
        db.query(DiningSession)
        .filter(DiningSession.table_id == table.id, DiningSession.status == "active")
        .first()
    )
    if existing:
        return existing

    pin = f"{secrets.randbelow(9000) + 1000}"
    sess = DiningSession(
        restaurant_id=restaurant_id,
        table_id=table.id,
        reservation_id=reservation.id if reservation else None,
        customer_name=customer_name.strip() or "Table Guest",
        guest_count=max(1, guest_count),
        session_source=session_source,
        status="active",
        session_token=secrets.token_urlsafe(24),
        table_pin=pin,
        created_by_admin_id=admin_id,
    )
    table.operational_status = "occupied"
    if reservation:
        prev = reservation.status
        reservation.status = "checked_in"
        reservation.table_id = table.id
        reservation.events.append(
            ReservationEvent(
                event_type="checked_in",
                from_status=prev,
                to_status="checked_in",
                actor_type="staff" if admin_id else "system",
                actor_id=admin_id,
                note=f"Checked in at Table {table.table_number}",
            )
        )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return sess
