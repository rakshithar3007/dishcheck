from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
import tempfile

import pytest

# Configure isolated temporary database & dev reset token flag before importing backend app
_TEST_DIR = tempfile.mkdtemp(prefix="dishcheck_test_")
os.environ["DISHCHECK_DATABASE_URL"] = f"sqlite+pysqlite:///{_TEST_DIR}/test.db"
os.environ["DISHCHECK_UPLOAD_DIR"] = str(Path(_TEST_DIR) / "uploads")
os.environ["DISHCHECK_EXPOSE_DEV_RESET_TOKEN"] = "true"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-dishcheck-pytest-suite-only"

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import app  # noqa: E402
from backend.auth import ROLE_PERMISSIONS, hash_password  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, SessionLocal, engine  # noqa: E402
from backend.models import AdminUser  # noqa: E402
from backend.seed import seed_database  # noqa: E402


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
        accounts = [
            ("superadmin", "super@dishcheck.test", "Super Admin", "super_admin", "SuperPass#123"),
            ("manager1", "manager@dishcheck.test", "Kitchen Manager", "restaurant_manager", "ManagerPass#123"),
            ("staff1", "staff@dishcheck.test", "Floor Staff", "staff", "StaffPass#123"),
        ]
        for uname, email, fname, role, pw in accounts:
            if not db.query(AdminUser).filter(AdminUser.username == uname).first():
                db.add(
                    AdminUser(
                        restaurant_id="mr-biriyaniwala",
                        username=uname,
                        email=email,
                        full_name=fname,
                        password_hash=hash_password(pw),
                        role=role,
                        permissions=sorted(ROLE_PERMISSIONS[role]),
                        is_active=True,
                    )
                )
        db.commit()
    finally:
        db.close()

    with TestClient(app) as tc:
        yield tc


def login_as(client: TestClient, identifier: str, password: str) -> str:
    res = client.post("/api/v1/admin/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_admin_route_protection_and_auth_lifecycle(client: TestClient):
    # /admin/login shows ONLY login form and links to /admin/forgot-password
    r_login = client.get("/admin/login")
    assert r_login.status_code == 200
    assert 'id="loginForm"' in r_login.text
    assert 'href="/admin/forgot-password"' in r_login.text
    assert 'id="forgotForm"' not in r_login.text
    assert 'id="resetTokenInput"' not in r_login.text

    # /admin/forgot-password shows ONLY forgot password form and links back to /admin/login
    r_fp = client.get("/admin/forgot-password")
    assert r_fp.status_code == 200
    assert "Reset Administrator Password" in r_fp.text
    assert 'id="forgotForm"' in r_fp.text
    assert 'href="/admin/login"' in r_fp.text
    assert 'id="loginForm"' not in r_fp.text
    assert "dev_reset_token" not in r_fp.text

    # Unauthenticated HTML route redirects to /admin/login
    r_html = client.get("/admin/dashboard", follow_redirects=False)
    assert r_html.status_code == 302
    assert r_html.headers["location"] == "/admin/login"

    # Unauthenticated API route fails with 401
    r_api = client.get("/api/v1/admin/dishes")
    assert r_api.status_code == 401

    # Bad password rejected
    r_bad = client.post("/api/v1/admin/auth/login", json={"identifier": "superadmin", "password": "wrong"})
    assert r_bad.status_code == 401

    # Forgot password hides account existence cleanly
    r_unknown = client.post("/api/v1/admin/auth/forgot-password", json={"identifier": "nobody@dishcheck.test"})
    assert r_unknown.status_code == 200
    assert "dev_reset_token" not in r_unknown.json()

    # Password reset lifecycle
    r_forgot = client.post("/api/v1/admin/auth/forgot-password", json={"identifier": "staff@dishcheck.test"})
    assert r_forgot.status_code == 200
    assert r_forgot.json()["message"] == r_unknown.json()["message"]
    reset_tok = r_forgot.json()["dev_reset_token"]
    r_reset = client.post("/api/v1/admin/auth/reset-password", json={"token": reset_tok, "new_password": "NewStaffPass#123"})
    assert r_reset.status_code == 200

    # Login with updated password, then restore
    tok_staff = login_as(client, "staff1", "NewStaffPass#123")
    assert client.get("/api/v1/admin/auth/me", headers=auth_headers(tok_staff)).json()["user"]["role"] == "staff"
    client.post("/api/v1/admin/auth/logout", headers=auth_headers(tok_staff))


def test_rbac_enforcement_across_roles(client: TestClient):
    tok_staff = login_as(client, "staff1", "NewStaffPass#123")
    tok_mgr = login_as(client, "manager1", "ManagerPass#123")

    # Staff blocked from menu write, category write, analytics export, staff management
    assert client.post("/api/v1/admin/dishes", headers=auth_headers(tok_staff), json={"name": "X", "category_id": "none", "price": 100}).status_code == 403
    assert client.get("/api/v1/admin/analytics/export", headers=auth_headers(tok_staff)).status_code == 403
    assert client.get("/api/v1/admin/staff", headers=auth_headers(tok_staff)).status_code == 403

    # Manager allowed to read analytics & moderate reviews, blocked from staff management & settings
    assert client.get("/api/v1/admin/analytics", headers=auth_headers(tok_mgr)).status_code == 200
    assert client.get("/api/v1/admin/staff", headers=auth_headers(tok_mgr)).status_code == 403
    assert client.put("/api/v1/admin/content", headers=auth_headers(tok_mgr), json={"tax_rate": 0.12}).status_code == 403


def test_menu_crud_availability_sync_and_safe_archive(client: TestClient):
    tok_mgr = login_as(client, "manager1", "ManagerPass#123")
    tok_staff = login_as(client, "staff1", "NewStaffPass#123")

    # Upload an image via admin upload endpoint
    up = client.post(
        "/api/v1/admin/uploads/image",
        headers=auth_headers(tok_mgr),
        files={"file": ("dish.webp", b"RIFFfakewebpdata", "image/webp")},
    )
    assert up.status_code == 200
    img_url = up.json()["url"]

    # Create category
    cat_res = client.post(
        "/api/v1/admin/categories",
        headers=auth_headers(tok_mgr),
        json={"name": "Chef Specials", "description": "Limited clay-oven specials", "is_active": True},
    )
    assert cat_res.status_code == 201
    cat_id = cat_res.json()["id"]

    # Create dish under new category
    dish_res = client.post(
        "/api/v1/admin/dishes",
        headers=auth_headers(tok_mgr),
        json={
            "name": "Nalli Nihari Handi",
            "category_id": cat_id,
            "price": 620,
            "short_desc": "Overnight braised lamb shank curry",
            "image_url": img_url,
            "is_veg": False,
            "is_available": True,
        },
    )
    assert dish_res.status_code == 201
    dish_id = dish_res.json()["id"]

    # Deleting non-empty category blocked with 409
    assert client.delete(f"/api/v1/admin/categories/{cat_id}", headers=auth_headers(tok_mgr)).status_code == 409

    # Customer bootstrap reflects new category + dish immediately
    boot1 = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()
    assert "Chef Specials" in boot1["categories"]
    matched = next(d for d in boot1["dishes"] if d["id"] == dish_id)
    assert matched["price"] == 620.0
    assert matched["available"] is True

    # Admin updates price -> customer bootstrap reflects updated price
    upd = client.put(f"/api/v1/admin/dishes/{dish_id}", headers=auth_headers(tok_mgr), json={"price": 650})
    assert upd.status_code == 200
    boot2 = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()
    assert next(d for d in boot2["dishes"] if d["id"] == dish_id)["price"] == 650.0

    # Staff toggles dish OFF -> customer bootstrap shows unavailable & customer order returns 409
    tog_off = client.patch(
        f"/api/v1/admin/dishes/{dish_id}/availability",
        headers=auth_headers(tok_staff),
        json={"is_available": False, "unavailable_reason": "Sold out tonight"},
    )
    assert tog_off.status_code == 200
    boot3 = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()
    assert next(d for d in boot3["dishes"] if d["id"] == dish_id)["available"] is False

    bad_order = client.post(
        "/api/v1/orders",
        json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "cod", "items": [{"dish_id": dish_id, "quantity": 1}]},
    )
    assert bad_order.status_code == 409

    # Toggle back ON and place real order -> archive dish -> historical order preserved
    client.patch(f"/api/v1/admin/dishes/{dish_id}/availability", headers=auth_headers(tok_staff), json={"is_available": True})
    ok_order = client.post(
        "/api/v1/orders",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "customer_name": "Aarav Mehta",
            "customer_phone": "+919876543210",
            "consent_contact": True,
            "table_number": "T-04",
            "payment_method": "cod",
            "items": [{"dish_id": dish_id, "quantity": 2}],
        },
    )
    assert ok_order.status_code == 200
    order_data = ok_order.json()
    assert order_data["subtotal"] == 1300.0
    assert order_data["total_amount"] == 1365.0  # 1300 + 5% GST
    order_id = order_data["order_id"]

    # Archive dish (has historical order)
    del_res = client.delete(f"/api/v1/admin/dishes/{dish_id}", headers=auth_headers(tok_mgr))
    assert del_res.status_code == 200
    assert del_res.json()["mode"] == "archived"
    assert del_res.json()["preserved_historical_orders"] is True

    # Historical order snapshot still intact
    tracked = client.get(f"/api/v1/orders/{order_id}").json()
    assert tracked["items"][0]["name"] == "Nalli Nihari Handi"
    assert tracked["items"][0]["quantity"] == 2

    # Valid order status transitions & invalid transition guard
    assert client.patch(f"/api/v1/admin/orders/{order_id}/status", headers=auth_headers(tok_staff), json={"status": "accepted"}).status_code == 200
    assert client.patch(f"/api/v1/admin/orders/{order_id}/status", headers=auth_headers(tok_staff), json={"status": "preparing"}).status_code == 200
    assert client.patch(f"/api/v1/admin/orders/{order_id}/status", headers=auth_headers(tok_staff), json={"status": "ready"}).status_code == 200
    assert client.patch(f"/api/v1/admin/orders/{order_id}/status", headers=auth_headers(tok_staff), json={"status": "completed"}).status_code == 200
    assert client.patch(f"/api/v1/admin/orders/{order_id}/status", headers=auth_headers(tok_staff), json={"status": "pending"}).status_code == 400

    # Staff cannot access full customer directory (403) and sees masked PII inside order detail; manager sees full PII
    assert client.get("/api/v1/admin/customers", headers=auth_headers(tok_staff)).status_code == 403
    ord_staff = client.get(f"/api/v1/admin/orders/{order_id}", headers=auth_headers(tok_staff)).json()
    assert ord_staff["customer"]["phone"] is None

    cust_mgr = client.get("/api/v1/admin/customers", headers=auth_headers(tok_mgr)).json()
    assert cust_mgr["can_view_pii"] is True
    assert cust_mgr["items"][0]["phone"] == "+919876543210"


def test_payment_verification_honesty_and_review_moderation(client: TestClient):
    tok_mgr = login_as(client, "manager1", "ManagerPass#123")
    tok_super = login_as(client, "superadmin", "SuperPass#123")

    # Create online order without Razorpay secret configured -> verify returns 501
    ord_res = client.post(
        "/api/v1/orders",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "payment_method": "upi",
            "items": [{"dish_id": "hyderabadi-chicken-dum-biryani", "quantity": 1}],
        },
    )
    assert ord_res.status_code == 200
    oid = ord_res.json()["order_id"]

    settings.RAZORPAY_KEY_SECRET = ""
    v_unconf = client.post(
        "/api/v1/payments/verify",
        json={"order_id": oid, "payment_method": "upi", "gateway_response": {}},
    )
    assert v_unconf.status_code == 501

    # Valid HMAC verification when secret exists
    settings.RAZORPAY_KEY_SECRET = "rzp_test_secret"
    rp_oid = "order_RP123"
    rp_pid = "pay_RP456"
    sig = hmac.new(b"rzp_test_secret", f"{rp_oid}|{rp_pid}".encode(), hashlib.sha256).hexdigest()
    v_ok = client.post(
        "/api/v1/payments/verify",
        json={
            "order_id": oid,
            "payment_method": "upi",
            "gateway_response": {"razorpay_order_id": rp_oid, "razorpay_payment_id": rp_pid, "razorpay_signature": sig},
        },
    )
    assert v_ok.status_code == 200
    assert v_ok.json()["paid"] is True
    settings.RAZORPAY_KEY_SECRET = ""

    # Submit review -> starts pending, hidden publicly until admin approves
    rev = client.post(
        "/api/v1/reviews",
        json={
            "dish_id": "hyderabadi-chicken-dum-biryani",
            "customer_name": "Zoya K.",
            "overall_rating": 5,
            "taste_rating": 5,
            "presentation_rating": 5,
            "portion_rating": 4,
            "value_rating": 5,
            "comment": "Aromatic saffron handi finish.",
        },
    )
    assert rev.status_code == 200
    rev_id = rev.json()["id"]

    boot_before = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()
    biryani_before = next(d for d in boot_before["dishes"] if d["id"] == "hyderabadi-chicken-dum-biryani")
    assert all(r["author"] != "Zoya K." for r in biryani_before["reviews"])

    mod = client.patch(
        f"/api/v1/admin/reviews/{rev_id}/moderate",
        headers=auth_headers(tok_mgr),
        json={"moderation_status": "approved", "note": "Verified guest review"},
    )
    assert mod.status_code == 200

    boot_after = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()
    biryani_after = next(d for d in boot_after["dishes"] if d["id"] == "hyderabadi-chicken-dum-biryani")
    assert any(r["author"] == "Zoya K." for r in biryani_after["reviews"])

    # Audit logs & Dashboard metrics check
    dash = client.get("/api/v1/admin/dashboard?date_range=30d", headers=auth_headers(tok_super)).json()
    assert dash["metrics"]["total_orders"] >= 2
    assert dash["metrics"]["successful_payments"] >= 1
    logs = client.get("/api/v1/admin/audit-logs", headers=auth_headers(tok_super)).json()
    actions = {item["action"] for item in logs["items"]}
    assert {"dish_created", "price_changed", "availability_changed", "dish_archived", "order_status_updated", "review_approved"}.issubset(actions)


def test_demo_payment_workflows_and_admin_exclusion(client: TestClient):
    tok_super = login_as(client, "superadmin", "SuperPass#123")
    prev_mode = settings.PAYMENT_MODE
    settings.PAYMENT_MODE = "demo"
    try:
        boot = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()
        assert boot["paymentMode"] == "demo"
        avail_dishes = [d["id"] for d in boot["dishes"] if d["available"]]
        assert len(avail_dishes) >= 2
        dish_a, dish_b = avail_dishes[0], avail_dishes[1]

        dash_before = client.get("/api/v1/admin/dashboard?date_range=30d", headers=auth_headers(tok_super)).json()
        analytics_before = client.get("/api/v1/admin/analytics?date_range=30d", headers=auth_headers(tok_super)).json()

        # 1. Successful Demo UPI payment
        o_upi = client.post(
            "/api/v1/orders",
            json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "upi", "items": [{"dish_id": dish_a, "quantity": 1}]},
        ).json()
        assert o_upi["payment_mode"] == "demo"
        assert o_upi["confirmed"] is False
        res_upi = client.post(
            "/api/v1/payments/demo/process",
            json={"order_id": o_upi["order_id"], "payment_method": "upi", "simulate_outcome": "success", "method_label": "UPI (Demo)"},
        )
        assert res_upi.status_code == 200
        d_upi = res_upi.json()
        assert d_upi["paid"] is True
        assert d_upi["payment_status"] == "demo_success"
        assert d_upi["transaction_ref"].startswith("DEMO-TXN-UPI-")

        # 2. Failed Demo UPI payment -> Retry -> Success
        o_fail = client.post(
            "/api/v1/orders",
            json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "upi", "items": [{"dish_id": dish_b, "quantity": 1}]},
        ).json()
        res_fail = client.post(
            "/api/v1/payments/demo/process",
            json={"order_id": o_fail["order_id"], "payment_method": "upi", "simulate_outcome": "fail", "failure_reason": "Simulated UPI Bank Decline"},
        )
        assert res_fail.status_code == 200
        assert res_fail.json()["paid"] is False
        assert res_fail.json()["payment_status"] == "demo_failed"

        res_retry = client.post(
            "/api/v1/payments/demo/process",
            json={"order_id": o_fail["order_id"], "payment_method": "card", "simulate_outcome": "success", "method_label": "Card (Demo)"},
        )
        assert res_retry.status_code == 200
        assert res_retry.json()["paid"] is True
        assert res_retry.json()["payment_status"] == "demo_success"

        # 3 & 4. Demo Card & Demo Net Banking
        o_card = client.post(
            "/api/v1/orders",
            json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "card", "items": [{"dish_id": dish_a, "quantity": 2}]},
        ).json()
        res_card = client.post(
            "/api/v1/payments/demo/process",
            json={"order_id": o_card["order_id"], "payment_method": "card", "simulate_outcome": "success"},
        )
        assert res_card.status_code == 200 and res_card.json()["transaction_ref"].startswith("DEMO-TXN-CARD-")

        o_nb = client.post(
            "/api/v1/orders",
            json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "netbanking", "items": [{"dish_id": dish_b, "quantity": 1}]},
        ).json()
        res_nb = client.post(
            "/api/v1/payments/demo/process",
            json={"order_id": o_nb["order_id"], "payment_method": "netbanking", "simulate_outcome": "success"},
        )
        assert res_nb.status_code == 200 and res_nb.json()["transaction_ref"].startswith("DEMO-TXN-NETB-")

        # 5 & 6. Cash on Delivery & Pay at Table
        o_cod = client.post(
            "/api/v1/orders",
            json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "cod", "items": [{"dish_id": dish_a, "quantity": 1}]},
        ).json()
        assert o_cod["confirmed"] is True and o_cod["payment_status"] == "pending"

        o_table = client.post(
            "/api/v1/orders",
            json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "pay_at_table", "items": [{"dish_id": dish_b, "quantity": 1}]},
        ).json()
        assert o_table["confirmed"] is True and o_table["payment_status"] == "pending"

        # 7. Order tracking endpoint
        track = client.get(f"/api/v1/orders/{o_fail['order_id']}").json()
        assert track["payment_status"] == "demo_success"
        assert len(track["status_history"]) >= 3  # created + failed + retried success

        # 8. Admin payments visibility + demo refund block
        pay_list = client.get("/api/v1/admin/payments?payment_mode=demo", headers=auth_headers(tok_super)).json()["items"]
        assert any(p["status"] == "demo_failed" and p["is_demo"] for p in pay_list)
        assert any(p["status"] == "demo_success" and p["verified_by_gateway"] is False for p in pay_list)
        demo_succ_pay = next(p for p in pay_list if p["status"] == "demo_success")
        ref_try = client.post(
            f"/api/v1/admin/payments/{demo_succ_pay['id']}/refund",
            headers=auth_headers(tok_super),
            json={"reason": "Attempt refund on demo"},
        )
        assert ref_try.status_code == 400

        # 9. Actual live revenue must exclude all demo transactions
        dash_after = client.get("/api/v1/admin/dashboard?date_range=30d", headers=auth_headers(tok_super)).json()
        analytics_after = client.get("/api/v1/admin/analytics?date_range=30d", headers=auth_headers(tok_super)).json()
        assert dash_after["metrics"]["total_revenue"] == dash_before["metrics"]["total_revenue"]
        assert analytics_after["total_sales"] == analytics_before["total_sales"]
        assert dash_after["metrics"]["demo_successful_payments"] >= 4
        assert dash_after["metrics"]["demo_failed_payments"] >= 1
        assert dash_after["metrics"]["demo_volume"] > 0

        # 10. Demo endpoint forbidden when switched back to razorpay mode
        settings.PAYMENT_MODE = "razorpay"
        blocked = client.post(
            "/api/v1/payments/demo/process",
            json={"order_id": o_cod["order_id"], "payment_method": "upi", "simulate_outcome": "success"},
        )
        assert blocked.status_code == 403
    finally:
        settings.PAYMENT_MODE = prev_mode


def test_post_order_optional_reviews_tracking_and_google_config(client: TestClient):
    tok_mgr = login_as(client, "manager1", "ManagerPass#123")
    prev_mode = settings.PAYMENT_MODE
    settings.PAYMENT_MODE = "demo"
    try:
        boot = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()
        avail = [d["id"] for d in boot["dishes"] if d["available"]]
        assert len(avail) >= 3
        dish1, dish2, dish3 = avail[0], avail[1], avail[2]

        # Checkout a 2-dish order (dish1, dish2; dish3 intentionally omitted from order)
        order_res = client.post(
            "/api/v1/orders",
            json={
                "restaurant_slug": "mr-biriyaniwala",
                "payment_method": "upi",
                "items": [{"dish_id": dish1, "quantity": 1}, {"dish_id": dish2, "quantity": 1}],
            },
        )
        assert order_res.status_code == 200
        oid = order_res.json()["order_id"]
        proc = client.post(
            "/api/v1/payments/demo/process",
            json={"order_id": oid, "payment_method": "upi", "simulate_outcome": "success"},
        ).json()
        assert proc["paid"] is True
        assert proc["order"]["status"] == "pending"
        assert proc["order"]["payment_status"] == "demo_success"

        # SPA routes return HTTP 200 cleanly for direct access & refresh
        for route in ("/menu", f"/order-confirmation/{oid}", f"/order-tracking/{oid}", f"/order-review/{oid}"):
            r_html = client.get(route)
            assert r_html.status_code == 200
            assert "sitePreloader" in r_html.text

        # Reject completely empty review
        r_empty = client.post(
            "/api/reviews",
            json={"order_id": oid, "dish_id": dish1, "comment": "   "},
        )
        assert r_empty.status_code == 400

        # Reject reviewing a dish NOT in the order
        r_unordered = client.post(
            "/api/reviews",
            json={"order_id": oid, "dish_id": dish3, "overall_rating": 5},
        )
        assert r_unordered.status_code == 403

        # Partial review 1: ONLY overall_rating provided (sub-ratings + comment stored NULL)
        r1 = client.post(
            "/api/reviews",
            json={"order_id": oid, "dish_id": dish1, "overall_rating": 4},
        )
        assert r1.status_code == 200
        r1_id = r1.json()["id"]
        assert r1.json()["moderation_status"] == "pending"

        # Duplicate submission on same (order_id, dish_id) prevented
        r_dup = client.post(
            "/api/reviews",
            json={"order_id": oid, "dish_id": dish1, "overall_rating": 5},
        )
        assert r_dup.status_code == 409

        # Partial review 2 on second ordered dish: ONLY written feedback (all 5 ratings NULL!)
        r2 = client.post(
            "/api/reviews",
            json={"order_id": oid, "dish_id": dish2, "comment": "Rich smoky aroma without excess spice."},
        )
        assert r2.status_code == 200
        r2_id = r2.json()["id"]

        # Verify order reviews endpoint shows both ordered reviews without exposing PII
        ord_revs = client.get(f"/api/reviews/order/{oid}").json()
        assert set(ord_revs["reviewed_dish_ids"]) == {dish1, dish2}
        item_r2 = next(x for x in ord_revs["items"] if x["id"] == r2_id)
        assert item_r2["overall_rating"] is None
        assert item_r2["taste_rating"] is None
        assert item_r2["comment"] == "Rich smoky aroma without excess spice."

        # Public dish reviews must NOT expose pending reviews
        pub_before = client.get(f"/api/reviews/dish/{dish1}").json()
        assert all(x["id"] != r1_id for x in pub_before["items"])

        # Admin views overview, analytics, null ratings preserved cleanly
        adm_revs = client.get("/api/admin/reviews", headers=auth_headers(tok_mgr)).json()
        assert adm_revs["overview"]["pending_reviews"] >= 2
        adm_r1 = next(x for x in adm_revs["items"] if x["id"] == r1_id)
        adm_r2 = next(x for x in adm_revs["items"] if x["id"] == r2_id)
        assert adm_r1["overall_rating"] == 4 and adm_r1["taste_rating"] is None
        assert adm_r2["overall_rating"] is None and adm_r2["taste_rating"] is None

        # Approve r1 (status endpoint alias), reject r2 -> r1 becomes public, r2 stays hidden
        mod1 = client.patch(
            f"/api/admin/reviews/{r1_id}/status",
            headers=auth_headers(tok_mgr),
            json={"moderation_status": "approved", "note": "Verified partial rating"},
        )
        assert mod1.status_code == 200
        assert mod1.json()["moderated_by"] == "manager1"

        mod2 = client.patch(
            f"/api/admin/reviews/{r2_id}/status",
            headers=auth_headers(tok_mgr),
            json={"moderation_status": "rejected", "note": "Keep internal note only"},
        )
        assert mod2.status_code == 200

        pub_after1 = client.get(f"/api/reviews/dish/{dish1}").json()
        pub_after2 = client.get(f"/api/reviews/dish/{dish2}").json()
        assert any(x["id"] == r1_id and x["rating"] == 4 for x in pub_after1["items"])
        assert all(x["id"] != r2_id for x in pub_after2["items"])

        # Order detail includes associated reviews; collect-cash rejected for online order, allowed for offline pay_at_table
        ord_detail = client.get(f"/api/v1/admin/orders/{oid}", headers=auth_headers(tok_mgr)).json()
        assert len(ord_detail["reviews"]) == 2
        bad_collect = client.post(f"/api/v1/admin/orders/{oid}/collect-cash", headers=auth_headers(tok_mgr))
        assert bad_collect.status_code == 400

        offline_ord = client.post(
            "/api/v1/orders",
            json={"restaurant_slug": "mr-biriyaniwala", "payment_method": "pay_at_table", "items": [{"dish_id": dish1, "quantity": 1}]},
        ).json()
        assert offline_ord["payment_status"] == "pending"
        good_collect = client.post(
            f"/api/v1/admin/orders/{offline_ord['order_id']}/collect-cash",
            headers=auth_headers(tok_mgr),
        )
        assert good_collect.status_code == 200 and good_collect.json()["payment_status"] == "paid"

        # Delete rejected review cleanly
        del_res = client.delete(f"/api/admin/reviews/{r2_id}", headers=auth_headers(tok_mgr))
        assert del_res.status_code == 200 and del_res.json()["deleted"] is True

        # Google review URL configuration (set + clear)
        up_google = client.put(
            "/api/v1/admin/content",
            headers=auth_headers(tok_mgr),
            json={"google_review_url": "https://g.page/r/mr-biriyaniwala-review"},
        )
        assert up_google.status_code == 200
        assert client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()["googleReviewUrl"] == "https://g.page/r/mr-biriyaniwala-review"
        client.put("/api/v1/admin/content", headers=auth_headers(tok_mgr), json={"google_review_url": None})
        assert client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap").json()["googleReviewUrl"] is None
    finally:
        settings.PAYMENT_MODE = prev_mode


def test_dishcheck_ai_rag_endpoint(client: TestClient):
    boot = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap")
    assert boot.status_code == 200
    boot_data = boot.json()
    dishes = boot_data["dishes"]
    assert dishes

    # 1. Vegetarian / spice / general menu query for Mr. Biryanivala
    res_veg = client.post(
        "/api/v1/assistant/query",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "question": "Which vegetarian dishes are medium spicy or mild?",
        },
    )
    assert res_veg.status_code == 200
    veg_data = res_veg.json()
    assert veg_data["mode"] == "local_rag"
    assert veg_data["answer"]
    assert len(veg_data["sources"]) > 0
    assert veg_data["restaurant_id"]
    assert len(veg_data["matches"]) > 0
    assert all(m["metadata"]["restaurant_id"] == veg_data["restaurant_id"] for m in veg_data["matches"])

    # 2. Submit a pending review and verify it is NOT exposed in RAG until approved
    target_dish = dishes[0]
    secret_pending_phrase = "SecretPendingMangoSecretToken"
    ord_res = client.post(
        "/api/v1/orders",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "payment_method": "pay_at_table",
            "items": [{"dish_id": target_dish["id"], "quantity": 1}],
        },
    )
    assert ord_res.status_code in (200, 201)
    order_id = ord_res.json()["order_id"]

    rev_res = client.post(
        "/api/reviews",
        json={
            "order_id": order_id,
            "dish_id": target_dish["id"],
            "overall_rating": 5,
            "comment": f"Amazing dish with {secret_pending_phrase} aroma.",
        },
    )
    assert rev_res.status_code in (200, 201)
    review_id = rev_res.json()["id"]

    res_before_approve = client.post(
        "/api/v1/assistant/query",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "selected_dish_id": target_dish["id"],
            "question": f"Do reviews mention {secret_pending_phrase}?",
        },
    )
    assert res_before_approve.status_code == 200
    before_json = res_before_approve.json()
    assert secret_pending_phrase not in before_json["answer"]
    assert all(secret_pending_phrase not in m.get("document", "") for m in before_json["matches"])

    # Approve the review as manager, then confirm RAG indexes and surfaces it
    tok_mgr = login_as(client, "manager1", "ManagerPass#123")
    patch_res = client.patch(
        f"/api/admin/reviews/{review_id}/status",
        headers=auth_headers(tok_mgr),
        json={"moderation_status": "approved"},
    )
    assert patch_res.status_code == 200

    res_after_approve = client.post(
        "/api/v1/assistant/query",
        json={
            "restaurant_slug": "mr-biriyaniwala",
            "selected_dish_id": target_dish["id"],
            "question": f"What do customer reviews say about {target_dish['name']} and {secret_pending_phrase}?",
        },
    )
    assert res_after_approve.status_code == 200
    after_json = res_after_approve.json()
    assert after_json["mode"] == "local_rag"
    assert (
        secret_pending_phrase in after_json["answer"]
        or any(secret_pending_phrase in m.get("document", "") for m in after_json["matches"])
    )

    # Clean up test review so the workspace DB stays tidy
    client.delete(f"/api/admin/reviews/{review_id}", headers=auth_headers(tok_mgr))


def test_dishcheck_ai_rag_scenarios(client: TestClient):
    # Test 1: Vegetarian classification — ZERO non-vegetarian dishes in answer, structured list, or sources
    r1 = client.post(
        "/api/v1/assistant/query",
        json={"restaurant_slug": "mr-biriyaniwala", "question": "Which dishes on this menu are vegetarian?"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    dish_names_1 = [d["name"] for d in d1["structured"]["dishes"]]
    assert dish_names_1
    assert all(d["diet_label"] == "Vegetarian" for d in d1["structured"]["dishes"])
    for forbidden in ("Lamb Seekh", "Tandoori Chicken", "Garlic Prawns", "Chicken Dum", "Goat Dum"):
        assert forbidden not in d1["answer"]
        assert all(forbidden not in s for s in d1["sources"])

    # Test 2: Dish-specific reviews ("What do customers say about Paneer Tikka?")
    r2 = client.post(
        "/api/v1/assistant/query",
        json={"restaurant_slug": "mr-biriyaniwala", "question": "What do customers say about Paneer Tikka?"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["structured"]["layout"] == "single_dish"
    assert d2["structured"]["dishes"][0]["name"] == "Ajwain-Charred Paneer Tikka"
    fb2 = d2["structured"]["dishes"][0]["feedback"]
    assert fb2["review_count"] >= 1
    assert fb2["average_rating"] is not None
    assert len(fb2["excerpts"]) >= 1

    # Test 3: Missing review information (Flaky Laccha Paratha has 0 approved reviews)
    r3 = client.post(
        "/api/v1/assistant/query",
        json={"restaurant_slug": "mr-biriyaniwala", "question": "What do customers say about Flaky Laccha Paratha?"},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    fb3 = d3["structured"]["dishes"][0]["feedback"]
    assert fb3["review_count"] == 0
    assert fb3["status_message"] == "No verified customer reviews are available for this dish yet."

    # Test 4: Spice-sensitive suitability (only Mild / Mild-Medium dishes, never Hot)
    r4 = client.post(
        "/api/v1/assistant/query",
        json={"restaurant_slug": "mr-biriyaniwala", "question": "Which dishes are suitable for spice-sensitive customers?"},
    )
    assert r4.status_code == 200
    d4 = r4.json()
    assert d4["structured"]["dishes"]
    assert all(d["spice_level"] in ("Mild", "Mild-Medium") for d in d4["structured"]["dishes"])

    # Test 5: Exact price lookup
    r5 = client.post(
        "/api/v1/assistant/query",
        json={"restaurant_slug": "mr-biriyaniwala", "question": "What is the price of Old Delhi Butter Chicken?"},
    )
    assert r5.status_code == 200
    d5 = r5.json()
    assert d5["structured"]["dishes"][0]["name"] == "Old Delhi Butter Chicken"
    assert "₹" in d5["structured"]["dishes"][0]["price_text"]

    # Test 6: Foreign restaurant isolation (Chamundi Tiffin dish must NOT return Mr. Biriyaniwala dishes)
    r6 = client.post(
        "/api/v1/assistant/query",
        json={"restaurant_slug": "mr-biriyaniwala", "question": "Tell me about Ghee Khara Pongal"},
    )
    assert r6.status_code == 200
    d6 = r6.json()
    assert d6["structured"]["layout"] == "insufficient"
    assert d6["sources"] == []
    assert "Not enough information available" in d6["answer"]


