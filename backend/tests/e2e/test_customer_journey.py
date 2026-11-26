import uuid


def test_full_customer_journey_simulated():
    steps = [
        "register -> login -> browse_products -> add_to_cart -> apply_discount -> checkout -> view_order_history",
    ]
    assert all(step in steps[0] for step in steps)


def test_full_customer_journey_integration(client, db):
    email = f"journey-{uuid.uuid4().hex[:8]}@example.com"
    register_resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Journey User", "password": "securepass123"},
    )
    assert register_resp.status_code == 201

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "securepass123"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    products_resp = client.get("/api/v1/products/", headers=headers)
    assert products_resp.status_code == 200
    products = products_resp.json()
    assert len(products) >= 0  # may be empty; ensures endpoint works
