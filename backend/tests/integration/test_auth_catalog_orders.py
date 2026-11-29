from fastapi import status
import uuid
import pytest


def test_register_user_success(client, db):
    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "New User", "password": "securepass123"},
    )
    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body["email"] == email
    assert "id" in body


def test_register_duplicate_email(client, db, test_user):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": test_user.email, "full_name": "Dup", "password": "securepass123"},
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_login_success(client, test_user):
    client.post(
        "/api/v1/auth/register",
        json={"email": "loginuser@example.com", "full_name": "Login Me", "password": "securepass123"},
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "loginuser@example.com", "password": "securepass123"},
    )
    assert response.status_code == status.HTTP_200_OK
    assert "access_token" in response.json()


def test_login_wrong_password(client, test_user):
    client.post(
        "/api/v1/auth/register",
        json={"email": test_user.email, "full_name": "Test", "password": "securepass123"},
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": test_user.email, "password": "wrong_password"},
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_get_products_unauthorized(client):
    # Catalog browsing is intentionally public; cart remains protected
    response = client.get("/api/v1/products/")
    assert response.status_code == status.HTTP_200_OK
    cart_response = client.get("/api/v1/cart/")
    assert cart_response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.usefixtures("sample_product")
def test_get_products_authorized(client, auth_headers):
    response = client.get("/api/v1/products/", headers=auth_headers)
    assert response.status_code == status.HTTP_200_OK
    assert isinstance(response.json(), list)


@pytest.mark.usefixtures("sample_product")
def test_get_product_by_id(client, auth_headers, sample_product):
    response = client.get(f"/api/v1/products/{sample_product.id}", headers=auth_headers)
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["id"] == sample_product.id


def test_get_product_not_found(client, auth_headers):
    response = client.get("/api/v1/products/999999", headers=auth_headers)
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.usefixtures("sample_product")
def test_create_order_requires_auth(client, sample_product):
    response = client.post("/api/v1/orders/", json={"product_id": sample_product.id, "quantity": 1})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.usefixtures("sample_product")
def test_create_order_success(client, auth_headers, sample_product, db):
    response = client.post(
        "/api/v1/orders/",
        json={"items": [{"product_id": sample_product.id, "quantity": 2}]},
        headers=auth_headers,
    )
    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert float(body["total_amount"]) == pytest.approx(float(sample_product.price * 2))


@pytest.mark.usefixtures("sample_product")
def test_create_order_increases_inventory_reservation(client, auth_headers, sample_product, db):
    response = client.post(
        "/api/v1/orders/",
        json={"items": [{"product_id": sample_product.id, "quantity": 5}]},
        headers=auth_headers,
    )
    assert response.status_code == status.HTTP_201_CREATED
    from app.models.models import Inventory
    inv = db.query(Inventory).filter(Inventory.product_id == sample_product.id).first()
    assert inv.reserved_quantity >= 5


@pytest.mark.usefixtures("sample_product")
def test_checkout_reduces_inventory_and_clears_cart(client, auth_headers, sample_product, db, test_user):
    cart_response = client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 3},
        headers=auth_headers,
    )
    assert cart_response.status_code == status.HTTP_201_CREATED

    order_response = client.post(
        "/api/v1/cart/checkout",
        json={"items": [{"product_id": sample_product.id, "quantity": 3}]},
        headers=auth_headers,
    )
    assert order_response.status_code == status.HTTP_201_CREATED
    order_id = order_response.json()["id"]
    total_amount = float(order_response.json()["total_amount"])

    checkout_response = client.post(
        "/api/v1/payments/card/process",
        json={
            "order_id": order_id,
            "amount": total_amount,
            "card_number": "4111111111111111",
            "cardholder_name": "Test Customer",
            "expiry_month": 12,
            "expiry_year": 2029,
            "cvv": "123",
            "save_card": False,
        },
        headers=auth_headers,
    )
    assert checkout_response.status_code == status.HTTP_200_OK

    from app.models.models import Inventory, CartItem
    inv = db.query(Inventory).filter(Inventory.product_id == sample_product.id).first()
    assert inv.quantity_on_hand < 100
    assert inv.reserved_quantity == 0
    assert db.query(CartItem).filter(CartItem.user_id == test_user.id).count() == 0
