from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import app
from backend.auth import ROLE_PERMISSIONS, create_access_token, hash_password
from backend.database import SessionLocal
from backend.models import AdminUser, Category


def _admin_headers() -> tuple[dict[str, str], str]:
    db = SessionLocal()
    try:
        admin = db.query(AdminUser).filter(AdminUser.restaurant_id == "mr-biriyaniwala").first()
        if admin is None:
            admin = AdminUser(
                restaurant_id="mr-biriyaniwala",
                username="nutrition_test_admin",
                email="nutrition_test_admin@dishcheck.test",
                full_name="Nutrition Test Admin",
                password_hash=hash_password("TestPass#123"),
                role="super_admin",
                permissions=sorted(ROLE_PERMISSIONS["super_admin"]),
                is_active=True,
            )
            db.add(admin)
            db.commit()
            db.refresh(admin)
        cat = db.query(Category).filter(Category.restaurant_id == "mr-biriyaniwala", Category.is_archived.is_(False)).first()
        assert cat is not None
        token = create_access_token(admin)
        return {"Authorization": f"Bearer {token}"}, cat.id
    finally:
        db.close()


def test_admin_dish_nutrition_auth_required():
    with TestClient(app) as client:
        r_post = client.post(
            "/api/v1/admin/dishes",
            json={"name": "Unauth Dish", "category_id": "any", "price": 100},
        )
        assert r_post.status_code == 401


def test_admin_dish_nutrition_crud_provenance_preserve_clear_and_public():
    created_id: str | None = None

    with TestClient(app) as client:
        headers, cat_id = _admin_headers()
        try:
            # 1. Create dish with partial nutrition & spoofed lab_verified provenance
            r_create = client.post(
                "/api/v1/admin/dishes",
                headers=headers,
                json={
                    "name": "Phase2 Nutrition Test Dish",
                    "category_id": cat_id,
                    "price": 250.0,
                    "nutrition_info": {
                        "calories_kcal": 420.0,
                        "protein_g": 24.0,
                        "sugar_g": None,
                        "salt_g": None,
                        "serving_size": "1 bowl (~320g)",
                        "source": "spoofed_source",
                        "verification_status": "lab_verified",
                    },
                },
            )
            assert r_create.status_code == 201, r_create.text
            created = r_create.json()
            created_id = created["id"]
            nut = created["nutrition_info"]
            assert nut is not None
            assert nut["calories_kcal"] == 420.0
            assert nut["protein_g"] == 24.0
            assert nut["sugar_g"] is None
            assert nut["salt_g"] is None
            assert nut["levels"] == {"calories": "Medium", "protein": "High", "sugar": None, "salt": None}
            assert nut["source"] == "admin_entered"
            assert nut["verification_status"] == "restaurant_reported_unverified"

            # 2. Update price WITHOUT nutrition_info -> must preserve existing nutrition_info
            r_preserve = client.put(
                f"/api/v1/admin/dishes/{created_id}",
                headers=headers,
                json={"price": 275.0},
            )
            assert r_preserve.status_code == 200, r_preserve.text
            preserved = r_preserve.json()
            assert preserved["price"] == 275.0
            assert preserved["nutrition_info"] is not None
            assert preserved["nutrition_info"]["calories_kcal"] == 420.0

            # 3. Verify Public bootstrap exposes nutrition for this dish and null for unedited dishes
            r_pub = client.get("/api/v1/public/restaurants/mr-biriyaniwala/bootstrap")
            assert r_pub.status_code == 200
            pub_dishes = r_pub.json()["dishes"]
            by_id = {d["id"]: d for d in pub_dishes}
            assert by_id[created_id]["nutrition"]["protein_g"] == 24.0
            other_dishes = [d for d in pub_dishes if d["id"] != created_id and d["nutrition"] is None]
            assert len(other_dishes) >= 1

            # 4. Update with full nutrition_info
            r_full = client.put(
                f"/api/v1/admin/dishes/{created_id}",
                headers=headers,
                json={
                    "nutrition_info": {
                        "calories_kcal": 210.0,
                        "protein_g": 8.5,
                        "sugar_g": 16.0,
                        "salt_g": 0.5,
                        "verification_status": "lab_verified",
                    }
                },
            )
            assert r_full.status_code == 200
            full_nut = r_full.json()["nutrition_info"]
            assert full_nut["levels"] == {"calories": "Low", "protein": "Low", "sugar": "High", "salt": "Low"}
            assert full_nut["verification_status"] == "restaurant_reported_unverified"

            # 5. Clear nutrition_info by sending null
            r_clear = client.put(
                f"/api/v1/admin/dishes/{created_id}",
                headers=headers,
                json={"nutrition_info": None},
            )
            assert r_clear.status_code == 200
            assert r_clear.json()["nutrition_info"] is None
        finally:
            if created_id:
                client.delete(f"/api/v1/admin/dishes/{created_id}", headers=headers)
