"""Comprehensive tests for Table Management, Reservations, Pre-Ordering, QR Ordering, Dining Sessions & Admin Sync."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend.app import app
from backend.auth import create_access_token
from backend.database import Base, SessionLocal, engine, ensure_schema_extensions
from backend.models import AdminUser, DiningSession, Dish, Order, Reservation, RestaurantTable
from backend.seed import seed_database


def _admin_headers(db) -> dict[str, str]:
    user = db.query(AdminUser).first()
    if not user:
        seed_database(db)
        user = db.query(AdminUser).first()
    token = create_access_token(user)
    return {"Authorization": f"Bearer {token}"}


def _tomorrow_ist() -> str:
    return (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=1)).strftime("%Y-%m-%d")


def test_tables_crud_and_qr_lifecycle():
    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    db = SessionLocal()
    seed_database(db)
    headers = _admin_headers(db)
    c = TestClient(app)

    # Create table
    r_create = c.post("/api/admin/tables", json={"table_number": "T99", "capacity": 6}, headers=headers)
    assert r_create.status_code == 200
    tid = r_create.json()["id"]
    qr_tok = r_create.json()["qr_token"]

    # Edit capacity
    r_edit = c.patch(f"/api/admin/tables/{tid}", json={"capacity": 8}, headers=headers)
    assert r_edit.status_code == 200

    # QR SVG generation
    r_svg = c.get(f"/api/admin/tables/{tid}/qr.svg", headers=headers)
    assert r_svg.status_code == 200
    assert "<svg" in r_svg.text

    # Valid QR resolution & invalid QR rejection
    assert c.get(f"/api/v1/tables/qr/{qr_tok}").status_code == 200
    assert c.get("/api/v1/tables/qr/invalid-token-xyz").status_code == 404

    # Cleanup
    db.query(DiningSession).filter(DiningSession.table_id == tid).delete()
    db.commit()
    r_del = c.delete(f"/api/admin/tables/{tid}", headers=headers)
    assert r_del.status_code == 200
    db.close()


def test_reservations_preorder_concurrency_and_checkin():
    Base.metadata.create_all(bind=engine)
    ensure_schema_extensions(engine)
    db = SessionLocal()
    seed_database(db)
    headers = _admin_headers(db)
    c = TestClient(app)
    day = _tomorrow_ist()

    # Over-capacity rejected
    r_big = c.post(
        "/api/v1/reservations",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "reservation_date": day,
            "reservation_time": "19:00",
            "guest_count": 25,
            "customer_name": "Big Party",
            "customer_phone": "9999999999",
        },
    )
    assert r_big.status_code == 409

    # Get available dish for pre-order
    dish = db.query(Dish).filter(Dish.is_available.is_(True), Dish.is_archived.is_(False)).first()
    r_po = c.post(
        "/api/v1/reservations",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "reservation_date": day,
            "reservation_time": "19:30",
            "guest_count": 4,
            "customer_name": "Preorder Guest",
            "customer_phone": "9888888888",
            "preorder_items": [{"dish_id": dish.id, "quantity": 2}],
            "idempotency_key": f"test-po-{datetime.now().timestamp()}",
        },
    )
    assert r_po.status_code == 200
    pub_tok = r_po.json()["public_token"]
    assert r_po.json()["has_preorder"] is True
    assert r_po.json()["preorder_items"][0]["quantity"] == 2

    # Public confirmation link & modify pre-order
    r_conf = c.get(f"/api/v1/reservations/confirmation/{pub_tok}")
    assert r_conf.status_code == 200
    r_mod = c.patch(
        f"/api/v1/reservations/confirmation/{pub_tok}",
        json={"preorder_items": [{"dish_id": dish.id, "quantity": 3}]},
    )
    assert r_mod.status_code == 200
    assert r_mod.json()["preorder_items"][0]["quantity"] == 3

    # Offline reservation + simultaneous double-booking prevention on specific table
    tbl = db.query(RestaurantTable).filter(RestaurantTable.capacity >= 2, RestaurantTable.is_active.is_(True)).first()

    def _try_book(idx: int):
        return c.post(
            "/api/admin/reservations",
            json={
                "customer_name": f"Concurrent {idx}",
                "customer_phone": "9777777777",
                "guest_count": 2,
                "reservation_date": day,
                "reservation_time": "20:00",
                "table_id": tbl.id,
                "source": "phone",
            },
            headers=headers,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        res_pair = list(pool.map(_try_book, [1, 2]))
    codes = sorted(r.status_code for r in res_pair)
    assert codes == [200, 409]

    # Check-in + multiple orders in same dining session + admin visibility
    winner = next(r.json() for r in res_pair if r.status_code == 200)
    r_ci = c.post(f"/api/admin/reservations/{winner['id']}/check-in", json={}, headers=headers)
    assert r_ci.status_code == 200
    pin = r_ci.json()["table_pin"]

    # Manual table entry rejected without PIN while occupied, accepted with PIN
    assert c.post("/api/v1/tables/verify-number", json={"table_number": tbl.table_number}).status_code == 403
    r_v = c.post("/api/v1/tables/verify-number", json={"table_number": tbl.table_number, "table_pin": pin})
    assert r_v.status_code == 200
    ds_tok = r_v.json()["dining_session_token"]

    # Two orders in same dining session
    o1 = c.post("/api/v1/orders", json={"restaurant_slug": "mr-biriyaniwala", "dining_session_token": ds_tok, "payment_method": "pay_at_table", "items": [{"dish_id": dish.id, "quantity": 1}]})
    o2 = c.post("/api/v1/orders", json={"restaurant_slug": "mr-biriyaniwala", "dining_session_token": ds_tok, "payment_method": "pay_at_table", "items": [{"dish_id": dish.id, "quantity": 2}]})
    assert o1.status_code == 200 and o2.status_code == 200
    assert o1.json()["dining_session_id"] == o2.json()["dining_session_id"]

    # Admin orders list sees both
    adm_orders = c.get("/api/v1/admin/orders", headers=headers).json()["items"]
    adm_ids = {o["id"] for o in adm_orders}
    assert o1.json()["order_id"] in adm_ids and o2.json()["order_id"] in adm_ids

    # Complete dining session
    sess_id = o1.json()["dining_session_id"]
    assert c.post(f"/api/admin/dining-sessions/{sess_id}/complete", json={"next_table_status": "available"}, headers=headers).status_code == 200

    # Cleanup test records
    for oid in (o1.json()["order_id"], o2.json()["order_id"]):
        db.query(Order).filter(Order.id == oid).delete()
    db.query(DiningSession).filter(DiningSession.id == sess_id).delete()
    db.query(Reservation).filter(Reservation.public_token.in_([pub_tok, winner["public_token"]])).delete()
    tbl.operational_status = "available"
    db.commit()
    db.close()
