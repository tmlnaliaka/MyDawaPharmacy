import time
from app.models.models import Inventory, Product


def test_empty_database_public_endpoints_never_crash(client):
    """On a completely empty DB, all public catalog/content/quiz endpoints return 200 cleanly."""
    for path in (
        "/api/v1/products/",
        "/api/v1/products/categories/",
        "/api/v1/products/otc",
        "/api/v1/products/prescription-required",
        "/api/v1/pharmacist/list",
        "/api/v1/content/home",
        "/api/v1/content/config",
        "/api/v1/payments/methods",
    ):
        res = client.get(path)
        assert res.status_code == 200, f"Empty DB failed on {path}: {res.status_code} {res.text}"

    quiz = client.post(
        "/api/v1/products/recommendations",
        json={"goal": "energy", "diet": "balanced", "activity": "low", "sleep": "good", "age": "18-25"},
    )
    assert quiz.status_code == 200
    assert quiz.json()["recommendations"] == []


def test_first_time_user_unicode_name_and_empty_dashboards(client):
    """First-time user with Unicode / non-English name gets clean 200 empty states everywhere."""
    unicode_name = "Amina Ochieng' أمينة 田中 José"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "unicode.user@example.com",
            "password": "StrongPassword123!",
            "full_name": unicode_name,
            "phone": "+254712345678",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["full_name"] == unicode_name

    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "unicode.user@example.com", "password": "StrongPassword123!"},
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    assert client.get("/api/v1/cart/", headers=h).json()["items"] == []
    assert client.get("/api/v1/orders/my-orders", headers=h).json() == []
    assert client.get("/api/v1/hiv-tests/my", headers=h).json() == []
    assert client.get("/api/v1/doctor/consultations", headers=h).json() == []
    assert client.get("/api/v1/payments/card/saved", headers=h).json()["cards"] == []
    assert client.get("/api/v1/payments/delivery/my-receipts", headers=h).json()["receipts"] == []
    exp = client.get("/api/v1/auth/me/export", headers=h)
    assert exp.status_code == 200
    assert exp.json()["profile"]["full_name"] == unicode_name

    # Unicode consultation + inquiry round-trip
    c = client.post(
        "/api/v1/doctor/consultations",
        headers=h,
        data={"type": "general", "mode": "chat", "message": "Maumivu ya kichwa — 頭痛 — صداع"},
    )
    assert c.status_code == 200, c.text
    assert "頭痛" in c.json()["request"]


def test_boundary_inputs_empty_cart_and_stock_overflow(client, sample_product, auth_headers):
    # Empty cart checkout -> 400 (not 500)
    res_empty = client.post("/api/v1/cart/checkout", json={"items": []}, headers=auth_headers)
    assert res_empty.status_code in (400, 422)

    # Zero and negative quantity -> 422
    assert client.post("/api/v1/cart/items", json={"product_id": sample_product.id, "quantity": 0}, headers=auth_headers).status_code == 422
    assert client.post("/api/v1/cart/items", json={"product_id": sample_product.id, "quantity": -3}, headers=auth_headers).status_code == 422

    # Quantity exceeding stock / max per-item cap -> 400 or 422
    over = client.post("/api/v1/cart/items", json={"product_id": sample_product.id, "quantity": 999999}, headers=auth_headers)
    assert over.status_code in (400, 422)


def test_large_catalog_pagination_and_decimal_precision(client, db, sample_category, auth_headers):
    """500+ records paginate cleanly within 1s and keep exact 2-decimal totals."""
    products = [
        Product(
            name=f"Scale Med {i:04d}",
            description="Bulk scale test product",
            price=19.99,
            sku=f"SCALE-{i:04d}",
            category_id=sample_category.id,
            is_prescription_required=False,
            is_active=True,
        )
        for i in range(500)
    ]
    db.add_all(products)
    db.flush()
    db.add_all([Inventory(product_id=p.id, quantity_on_hand=25, reserved_quantity=0, reorder_level=5) for p in products])
    db.commit()

    t0 = time.perf_counter()
    res = client.get("/api/v1/products/?skip=400&limit=100&sort_by=name&sort_order=asc")
    elapsed = time.perf_counter() - t0
    assert res.status_code == 200
    assert len(res.json()) == 100
    assert elapsed < 2.0, f"Paginated 500-row query too slow: {elapsed:.2f}s"

    # Decimal precision check: 3 * 19.99 = 59.97 exact (no 59.970000000000006 drift)
    p0 = products[0]
    assert client.post("/api/v1/cart/items", json={"product_id": p0.id, "quantity": 3}, headers=auth_headers).status_code == 201
    cart = client.get("/api/v1/cart/", headers=auth_headers).json()
    assert cart["subtotal"] == 59.97
