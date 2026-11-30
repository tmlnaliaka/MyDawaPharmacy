"""Phase 15 performance, N+1 query elimination, and caching regression tests."""
from contextlib import contextmanager

from sqlalchemy import event

from app.models.models import Category, Inventory, Product


@contextmanager
def count_sql_queries(db):
    """Count SQL SELECT/DML statements executed on the session's engine."""
    counter = {"count": 0, "statements": []}
    engine = db.get_bind()

    def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        counter["count"] += 1
        counter["statements"].append(statement)

    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        yield counter
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)


def _seed_products(db, count: int = 6) -> list[Product]:
    cat = db.query(Category).filter(Category.name == "PerfCat").first()
    if not cat:
        cat = Category(name="PerfCat", description="Performance test category")
        db.add(cat)
        db.flush()

    created = []
    for idx in range(count):
        p = Product(
            name=f"PerfMed {idx}",
            sku=f"PERF-SKU-{idx}",
            price=10.0 + idx,
            category_id=cat.id,
            is_prescription_required=False,
            is_active=True,
        )
        db.add(p)
        db.flush()
        db.add(Inventory(product_id=p.id, quantity_on_hand=50, reserved_quantity=0, reorder_level=10))
        created.append(p)
    db.commit()
    return created


def test_cart_get_avoids_n_plus_1_product_queries(client, db, auth_headers):
    """GET /api/v1/cart/ with 6 items must eager-load CartItem.product (no N+1 SELECTs)."""
    products = _seed_products(db, count=6)
    for p in products:
        res = client.post(
            "/api/v1/cart/items",
            json={"product_id": p.id, "quantity": 1},
            headers=auth_headers,
        )
        assert res.status_code in (200, 201)

    with count_sql_queries(db) as q:
        res = client.get("/api/v1/cart/", headers=auth_headers)

    assert res.status_code == 200
    assert len(res.json()["items"]) == 6
    # Auth lookup + 1 joined cart query (+ optional role check) <= 5 total; N+1 would be >= 9
    assert q["count"] <= 5, f"Expected <=5 SQL queries (no N+1), got {q['count']}: {q['statements']}"


def test_categories_endpoint_uses_ttl_cache_and_cache_control(client, db):
    """GET /api/v1/products/categories/ caches in-process and emits Cache-Control header."""
    from app.core.cache import catalog_cache

    catalog_cache.clear()
    try:
        _seed_products(db, count=1)

        first = client.get("/api/v1/products/categories/")
        assert first.status_code == 200
        assert "max-age=" in first.headers.get("Cache-Control", "")

        with count_sql_queries(db) as q:
            second = client.get("/api/v1/products/categories/")

        assert second.status_code == 200
        assert second.json() == first.json()
        assert q["count"] == 0, f"Expected 0 DB queries on cache hit, got {q['count']}"
    finally:
        catalog_cache.clear()


def test_static_css_and_js_include_cache_control(client):
    """Static CSS/JS assets served by FastAPI must include Cache-Control headers."""
    res_css = client.get("/css/main.css")
    assert res_css.status_code == 200
    assert "max-age=" in res_css.headers.get("Cache-Control", "")

    res_js = client.get("/js/api.js")
    assert res_js.status_code == 200
    assert "max-age=" in res_js.headers.get("Cache-Control", "")
