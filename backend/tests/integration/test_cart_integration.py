import uuid
import pytest
from fastapi import status


@pytest.mark.usefixtures("sample_product")
def test_add_to_cart(client, auth_headers, sample_product):
    response = client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 2},
        headers=auth_headers,
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()["product_id"] == sample_product.id
    assert response.json()["quantity"] == 2


@pytest.mark.usefixtures("sample_product")
def test_add_duplicate_increments_quantity(client, auth_headers, sample_product):
    client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 1},
        headers=auth_headers,
    )
    response = client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 2},
        headers=auth_headers,
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()["quantity"] == 3


@pytest.mark.usefixtures("sample_product")
def test_update_cart_quantity(client, auth_headers, sample_product):
    client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 1},
        headers=auth_headers,
    )
    response = client.put(
        "/api/v1/cart/items/1",
        json={"quantity": 5},
        headers=auth_headers,
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["quantity"] == 5


@pytest.mark.usefixtures("sample_product")
def test_remove_from_cart(client, auth_headers, sample_product):
    client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 1},
        headers=auth_headers,
    )
    response = client.delete("/api/v1/cart/items/1", headers=auth_headers)
    assert response.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.usefixtures("sample_product")
def test_clear_cart(client, auth_headers, sample_product):
    client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 2},
        headers=auth_headers,
    )
    response = client.delete("/api/v1/cart/", headers=auth_headers)
    assert response.status_code == status.HTTP_204_NO_CONTENT
    get_response = client.get("/api/v1/cart/", headers=auth_headers)
    assert get_response.json()["item_count"] == 0


@pytest.mark.usefixtures("sample_product")
def test_get_cart_total_with_items(client, auth_headers, sample_product):
    client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 2},
        headers=auth_headers,
    )
    response = client.get("/api/v1/cart/", headers=auth_headers)
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["item_count"] == 2
    assert data["subtotal"] > 0
    assert data["total"] >= data["subtotal"]


@pytest.mark.usefixtures("sample_product")
def test_apply_discount_code(client, auth_headers, sample_product):
    client.post(
        "/api/v1/cart/items",
        json={"product_id": sample_product.id, "quantity": 1},
        headers=auth_headers,
    )
    response = client.post("/api/v1/cart/apply-discount", json={"code": "SAVE10"}, headers=auth_headers)
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["discount_amount"] > 0
