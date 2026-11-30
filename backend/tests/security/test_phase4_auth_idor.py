from datetime import timedelta
import pytest
from app.api.v1.endpoints.auth import create_access_token, get_password_hash
from app.models.models import (
    CartItem,
    MpesaTransaction,
    Order,
    OrderStatus,
    Payment,
    PaymentMethodType,
    PaymentStatus,
    User,
)


def _make_user(db, email: str, is_active: bool = True) -> tuple[User, dict]:
    u = User(
        email=email,
        hashed_password=get_password_hash("Password123!"),
        full_name=email.split("@")[0],
        is_active=is_active,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    tok = create_access_token(data={"sub": str(u.id)})
    return u, {"Authorization": f"Bearer {tok}"}


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/cart/"),
        ("GET", "/api/v1/orders/my-orders"),
        ("GET", "/api/v1/hiv-tests/my"),
        ("GET", "/api/v1/doctor/consultations"),
        ("GET", "/api/v1/pharmacist/pending-orders"),
        ("GET", "/api/v1/inventory/"),
        ("GET", "/api/v1/payments/card/saved"),
        ("GET", "/api/v1/payments/delivery/my-receipts"),
        ("GET", "/metrics"),
    ],
)
def test_protected_routes_reject_logged_out_requests(client, method, path):
    res = client.request(method, path)
    assert res.status_code == 401, f"{method} {path} returned {res.status_code}"


@pytest.mark.parametrize(
    "method,path,payload",
    [
        ("GET", "/api/v1/pharmacist/pending-orders", None),
        ("GET", "/api/v1/pharmacist/audit-logs", None),
        ("GET", "/api/v1/inventory/", None),
        ("GET", "/api/v1/hiv-tests/", None),
        ("GET", "/api/v1/doctor/consultations/queue", None),
        ("GET", "/api/v1/content/inquiries", None),
        ("GET", "/metrics", None),
        ("POST", "/api/v1/payments/delivery/verify", {"receipt_number": "RCP-1", "verification_code": "123456"}),
        ("POST", "/api/v1/payments/delivery/RCP-1/mark-paid", None),
    ],
)
def test_customer_cannot_access_staff_or_admin_routes(client, auth_headers, method, path, payload):
    res = client.request(method, path, headers=auth_headers, json=payload)
    assert res.status_code == 403, f"Customer got {res.status_code} on {method} {path}"


def test_cross_user_idor_blocked_across_orders_cart_payments_mpesa_and_rx(client, db, sample_product):
    user_a, headers_a = _make_user(db, "idor_a@example.com")
    user_b, headers_b = _make_user(db, "idor_b@example.com")

    # Create User B's cart item, order, payment, and M-Pesa transaction
    cart_b = CartItem(user_id=user_b.id, product_id=sample_product.id, quantity=1)
    order_b = Order(
        user_id=user_b.id,
        order_number="ORD-IDOR-B1",
        status=OrderStatus.AWAITING_PAYMENT,
        total_amount=50.0,
    )
    db.add_all([cart_b, order_b])
    db.flush()

    pay_b = Payment(
        order_id=order_b.id,
        amount=50.0,
        payment_method=PaymentMethodType.MPESA,
        transaction_id="TXN-IDOR-B1",
        status=PaymentStatus.PENDING,
    )
    db.add(pay_b)
    db.flush()

    mpesa_b = MpesaTransaction(
        payment_id=pay_b.id,
        merchant_request_id="MR-IDOR-B1",
        checkout_request_id="CR-IDOR-B1",
        phone_number="254712345678",
    )
    db.add(mpesa_b)
    db.commit()

    # User A tries to read/modify User B's resources
    assert client.get(f"/api/v1/orders/{order_b.id}", headers=headers_a).status_code == 403
    assert client.put(f"/api/v1/cart/items/{cart_b.id}", headers=headers_a, json={"quantity": 5}).status_code == 404
    assert client.delete(f"/api/v1/cart/items/{cart_b.id}", headers=headers_a).status_code == 404
    assert client.get(f"/api/v1/payments/payment/{pay_b.id}", headers=headers_a).status_code == 403
    assert client.get(f"/api/v1/payments/order/{order_b.id}/payments", headers=headers_a).status_code == 403
    assert client.post(
        f"/api/v1/payments/payment/{pay_b.id}/cancel?reason=hijack",
        headers=headers_a,
    ).status_code == 403
    assert client.get(
        "/api/v1/payments/mpesa/status/MR-IDOR-B1/CR-IDOR-B1",
        headers=headers_a,
    ).status_code == 403

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    assert client.post(
        "/api/v1/prescriptions/upload",
        headers=headers_a,
        data={"order_id": str(order_b.id)},
        files={"file": ("rx.png", png, "image/png")},
    ).status_code == 404


def test_inactive_user_cannot_upload_prescription(client, db):
    _, inactive_headers = _make_user(db, "inactive_rx@example.com", is_active=False)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    res = client.post(
        "/api/v1/prescriptions/upload",
        headers=inactive_headers,
        files={"file": ("rx.png", png, "image/png")},
    )
    assert res.status_code == 403


def test_expired_token_rejected(client, test_user):
    expired_tok = create_access_token(data={"sub": str(test_user.id)}, expires_delta=timedelta(seconds=-10))
    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
    assert res.status_code == 401


def test_token_refresh_rotates_and_revokes_previous_token(client, test_user):
    old_tok = create_access_token(data={"sub": str(test_user.id)})
    old_headers = {"Authorization": f"Bearer {old_tok}"}

    res = client.post("/api/v1/auth/refresh", headers=old_headers)
    assert res.status_code == 200, res.text
    new_tok = res.json()["access_token"]
    assert new_tok != old_tok

    # New token works; old token is revoked
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_tok}"}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401


def test_change_password_and_reset_password_lifecycle(client, db):
    user, headers = _make_user(db, "pwlife@example.com")

    # Wrong current password rejected
    bad = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "WrongPassword!", "new_password": "NewPassword456!"},
    )
    assert bad.status_code == 400

    # Valid password change succeeds and invalidates old password
    ok = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "Password123!", "new_password": "NewPassword456!"},
    )
    assert ok.status_code == 200, ok.text
    assert client.post("/api/v1/auth/login", json={"email": user.email, "password": "Password123!"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": user.email, "password": "NewPassword456!"}).status_code == 200

    # Password reset request never leaks non-existent email
    unknown = client.post("/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"})
    assert unknown.status_code == 200
    assert "reset_token" not in unknown.json()

    # Password reset for real user -> single-use token
    req_res = client.post("/api/v1/auth/password-reset/request", json={"email": user.email})
    assert req_res.status_code == 200
    reset_token = req_res.json().get("reset_token")
    assert reset_token

    conf = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": "ResetPassword789!"},
    )
    assert conf.status_code == 200, conf.text

    # Reusing the same reset token must fail
    replay = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": "AnotherPassword999!"},
    )
    assert replay.status_code == 400

    # New password logs in cleanly
    assert client.post("/api/v1/auth/login", json={"email": user.email, "password": "ResetPassword789!"}).status_code == 200
