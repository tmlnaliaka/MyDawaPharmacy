from app.models.models import AuditLog, CartItem, Inventory, Order, OrderItem, OrderStatus


def test_product_crud_lifecycle_and_duplicate_sku(client, db, sample_category, auth_headers, pharmacist_auth_headers):
    payload = {
        "name": "Zinc 50mg Tablets",
        "description": "Immune support supplement",
        "price": 15.50,
        "sku": "SKU-ZINC-50",
        "category_id": sample_category.id,
        "is_prescription_required": False,
        "dosage_form": "Tablet",
        "strength": "50mg",
        "initial_stock": 40,
        "reorder_level": 10,
    }

    # Customer cannot create product
    assert client.post("/api/v1/products/", json=payload, headers=auth_headers).status_code == 403

    # Negative price rejected
    bad = {**payload, "price": -5.0, "sku": "SKU-NEG"}
    assert client.post("/api/v1/products/", json=bad, headers=pharmacist_auth_headers).status_code == 422

    # Staff creates product + initial inventory
    created = client.post("/api/v1/products/", json=payload, headers=pharmacist_auth_headers)
    assert created.status_code == 201, created.text
    prod = created.json()
    pid = prod["id"]
    assert prod["inventory"]["quantity_on_hand"] == 40

    # Duplicate SKU returns 409 Conflict
    dup = client.post("/api/v1/products/", json=payload, headers=pharmacist_auth_headers)
    assert dup.status_code == 409

    # Update product
    updated = client.put(
        f"/api/v1/products/{pid}",
        json={"name": "Zinc 50mg Extra", "price": 18.00},
        headers=pharmacist_auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Zinc 50mg Extra"
    assert updated.json()["price"] == 18.00

    # Attach an historical order item, then soft-delete product -> order item must remain intact
    order = Order(
        user_id=1,
        order_number="ORD-HIST-CRUD",
        status=OrderStatus.DELIVERED,
        total_amount=18.00,
    )
    db.add(order)
    db.flush()
    oi = OrderItem(order_id=order.id, product_id=pid, quantity=1, unit_price=18.00)
    db.add(oi)
    db.commit()

    deleted = client.delete(f"/api/v1/products/{pid}", headers=pharmacist_auth_headers)
    assert deleted.status_code == 200, deleted.text

    # Hidden from public catalog listing
    listed_ids = [p["id"] for p in client.get("/api/v1/products/").json()]
    assert pid not in listed_ids

    # Historical OrderItem still exists and links cleanly
    assert db.query(OrderItem).filter(OrderItem.id == oi.id).first() is not None


def test_product_sorting_and_pagination(client, sample_category, pharmacist_auth_headers):
    items = [
        {"name": "Alpha Vit", "price": 30.0, "sku": "SORT-A", "category_id": sample_category.id, "initial_stock": 10},
        {"name": "Beta Vit", "price": 10.0, "sku": "SORT-B", "category_id": sample_category.id, "initial_stock": 10},
        {"name": "Gamma Vit", "price": 20.0, "sku": "SORT-C", "category_id": sample_category.id, "initial_stock": 10},
    ]
    for it in items:
        assert client.post("/api/v1/products/", json=it, headers=pharmacist_auth_headers).status_code == 201

    asc = client.get("/api/v1/products/?sort_by=price&sort_order=asc").json()
    prices_asc = [p["price"] for p in asc]
    assert prices_asc == sorted(prices_asc)

    desc = client.get("/api/v1/products/?sort_by=price&sort_order=desc").json()
    prices_desc = [p["price"] for p in desc]
    assert prices_desc == sorted(prices_desc, reverse=True)

    names = [p["name"] for p in client.get("/api/v1/products/?sort_by=name&sort_order=asc").json()]
    assert names == sorted(names, key=str.lower)

    # Pagination
    page1 = client.get("/api/v1/products/?skip=0&limit=2").json()
    page2 = client.get("/api/v1/products/?skip=2&limit=2").json()
    assert len(page1) == 2
    assert len(page2) >= 1
    assert not ({p["id"] for p in page1} & {p["id"] for p in page2})

    # Pagination cap > 200 rejected
    assert client.get("/api/v1/products/?limit=500").status_code == 422


def test_inventory_adjustment_validation_and_audit(client, db, sample_product, auth_headers, pharmacist_auth_headers):
    # Customer gets 403
    res_cust = client.patch(
        f"/api/v1/inventory/{sample_product.id}",
        json={"quantity_on_hand": 200, "reorder_level": 15},
        headers=auth_headers,
    )
    assert res_cust.status_code == 403

    # Reserve 10 units so quantity_on_hand < reserved_quantity can be tested
    inv = db.query(Inventory).filter(Inventory.product_id == sample_product.id).first()
    inv.reserved_quantity = 10
    db.commit()

    bad = client.patch(
        f"/api/v1/inventory/{sample_product.id}",
        json={"quantity_on_hand": 5},
        headers=pharmacist_auth_headers,
    )
    assert bad.status_code == 400

    # Valid adjustment persists and creates audit log
    ok = client.patch(
        f"/api/v1/inventory/{sample_product.id}",
        json={"quantity_on_hand": 150, "reorder_level": 20},
        headers=pharmacist_auth_headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["quantity_on_hand"] == 150
    assert ok.json()["reorder_level"] == 20
    assert ok.json()["available"] == 140

    log = db.query(AuditLog).filter(AuditLog.action_taken == "INVENTORY_ADJUSTED").first()
    assert log is not None


def test_cart_duplicate_product_merges_without_duplicate_rows(client, db, test_user, sample_product, auth_headers):
    r1 = client.post("/api/v1/cart/items", json={"product_id": sample_product.id, "quantity": 2}, headers=auth_headers)
    r2 = client.post("/api/v1/cart/items", json={"product_id": sample_product.id, "quantity": 3}, headers=auth_headers)
    assert r1.status_code == 201 and r2.status_code == 201

    rows = db.query(CartItem).filter(CartItem.user_id == test_user.id, CartItem.product_id == sample_product.id).all()
    assert len(rows) == 1
    assert rows[0].quantity == 5
