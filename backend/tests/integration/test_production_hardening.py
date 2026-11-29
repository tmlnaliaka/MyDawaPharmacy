from decimal import Decimal
import io
import pytest

from app.api.v1.endpoints.auth import get_password_hash
from app.core.config import DEFAULT_ENCRYPTION_KEY, DEFAULT_SECRET_KEY, Settings, settings
from app.models.models import Order, OrderStatus, Role, User


def _create_admin_headers(client, db):
    admin = db.query(User).filter(User.email == "admin@test.com").first()
    if not admin:
        admin = User(
            email="admin@test.com",
            hashed_password=get_password_hash("adminpass123"),
            full_name="Admin User",
            is_active=True,
        )
        db.add(admin)
        db.flush()
        role = db.query(Role).filter(Role.name == "admin").first()
        admin.roles.append(role)
        db.commit()
    res = client.post("/api/v1/auth/login", json={"email": "admin@test.com", "password": "adminpass123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _create_order(db, user: User, total: Decimal = Decimal("500.00")) -> Order:
    order = Order(
        user_id=user.id,
        order_number=f"ORD-TEST-{user.id}-{int(total)}",
        status=OrderStatus.AWAITING_PAYMENT,
        total_amount=total,
        currency="KES",
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def test_public_catalog_and_categories_accessible_without_auth(client, sample_product):
    res_products = client.get("/api/v1/products/")
    assert res_products.status_code == 200
    assert any(p["name"] == "Paracetamol 500mg" for p in res_products.json())

    res_cats = client.get("/api/v1/products/categories/")
    assert res_cats.status_code == 200
    assert any(c["name"] == "Pain Relief" for c in res_cats.json())


def test_public_config_defaults_to_kes_and_demo_mode_false(client):
    res = client.get("/api/v1/content/config")
    assert res.status_code == 200
    body = res.json()
    assert body["currency"] == "KES"
    assert body["demo_mode"] is False


def test_metrics_requires_admin_role(client, db, auth_headers, pharmacist_auth_headers):
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers=auth_headers).status_code == 403
    assert client.get("/metrics", headers=pharmacist_auth_headers).status_code == 403

    admin_headers = _create_admin_headers(client, db)
    res = client.get("/metrics", headers=admin_headers)
    assert res.status_code == 200


def test_production_config_fails_fast_on_default_secrets():
    with pytest.raises(RuntimeError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=DEFAULT_SECRET_KEY,
            ENCRYPTION_KEY=DEFAULT_ENCRYPTION_KEY,
        ).validate_production_settings()

    # Strong secrets pass validation
    valid = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="a" * 40,
        ENCRYPTION_KEY="b" * 40,
    )
    valid.validate_production_settings()


def test_payment_rejects_client_amount_tampering(client, db, test_user, auth_headers):
    order = _create_order(db, test_user, Decimal("1200.00"))

    res_mpesa = client.post(
        "/api/v1/payments/mpesa/initiate",
        json={"order_id": order.id, "phone_number": "254712345678", "amount": 1.00},
        headers=auth_headers,
    )
    assert res_mpesa.status_code == 400
    assert "Amount mismatch" in res_mpesa.json()["detail"]

    res_cod = client.post(
        "/api/v1/payments/delivery/receipt",
        json={
            "order_id": order.id,
            "delivery_address": "Westlands, Nairobi",
            "recipient_name": "Test User",
            "recipient_phone": "+254712345678",
            "amount_due": 5.00,
        },
        headers=auth_headers,
    )
    assert res_cod.status_code == 400
    assert "Amount mismatch" in res_cod.json()["detail"]


def test_delivery_receipt_rbac_and_ownership(client, db, test_user, auth_headers, pharmacist_auth_headers):
    order = _create_order(db, test_user, Decimal("850.00"))

    res = client.post(
        "/api/v1/payments/delivery/receipt",
        json={
            "order_id": order.id,
            "delivery_address": "Kilimani, Nairobi",
            "recipient_name": "Test User",
            "recipient_phone": "+254712345678",
            "amount_due": 850.00,
        },
        headers=auth_headers,
    )
    assert res.status_code == 200
    receipt = res.json()
    assert receipt["currency"] == "KES"

    # Customer cannot self-verify or mark paid
    assert client.post(
        "/api/v1/payments/delivery/verify",
        json={"receipt_number": receipt["receipt_number"], "verification_code": receipt["verification_code"]},
        headers=auth_headers,
    ).status_code == 403

    assert client.post(
        f"/api/v1/payments/delivery/{receipt['receipt_number']}/mark-paid",
        headers=auth_headers,
    ).status_code == 403

    # Pharmacist can verify
    verify_res = client.post(
        "/api/v1/payments/delivery/verify",
        json={"receipt_number": receipt["receipt_number"], "verification_code": receipt["verification_code"]},
        headers=pharmacist_auth_headers,
    )
    assert verify_res.status_code == 200
    assert verify_res.json()["is_verified"] is True


def test_mpesa_callback_secret_check(client, monkeypatch):
    monkeypatch.setattr(settings, "MPESA_CALLBACK_SECRET", "top-secret-webhook")
    payload = {
        "Body": {
            "stkCallback": {
                "MerchantRequestID": "req-1",
                "CheckoutRequestID": "chk-1",
                "ResultCode": 0,
                "ResultDesc": "Success",
            }
        }
    }
    res_bad = client.post("/api/v1/payments/mpesa/callback", json=payload)
    assert res_bad.status_code == 403

    res_ok = client.post(
        "/api/v1/payments/mpesa/callback",
        json=payload,
        headers={"X-Mpesa-Callback-Secret": "top-secret-webhook"},
    )
    assert res_ok.status_code == 200


def test_hiv_test_upload_and_pharmacist_review(client, auth_headers, pharmacist_auth_headers):
    res = client.post(
        "/api/v1/hiv-tests/upload",
        data={
            "test_date": "2026-11-20",
            "facility": "Nairobi Hospital",
            "test_result": "negative",
            "test_type": "rapid",
            "notes": "Routine check",
        },
        files={"file": ("result.pdf", io.BytesIO(b"%PDF-1.4 sample"), "application/pdf")},
        headers=auth_headers,
    )
    assert res.status_code == 200
    sub_id = res.json()["submission"]["id"]

    # Customer sees own submission, cannot list all
    my_res = client.get("/api/v1/hiv-tests/my", headers=auth_headers)
    assert my_res.status_code == 200
    assert len(my_res.json()) == 1
    assert client.get("/api/v1/hiv-tests/", headers=auth_headers).status_code == 403

    # Pharmacist lists and reviews
    staff_res = client.get("/api/v1/hiv-tests/", headers=pharmacist_auth_headers)
    assert staff_res.status_code == 200
    assert len(staff_res.json()) == 1

    review_res = client.post(
        f"/api/v1/hiv-tests/{sub_id}/review",
        json={"status": "REVIEWED", "review_notes": "Verified negative result."},
        headers=pharmacist_auth_headers,
    )
    assert review_res.status_code == 200
    assert review_res.json()["submission"]["status"] == "REVIEWED"


def test_full_consultation_booking_multipart_and_staff_response(client, auth_headers, pharmacist_auth_headers):
    res = client.post(
        "/api/v1/doctor/consultations",
        data={
            "type": "prescription",
            "preferred_date": "2026-12-01",
            "preferred_time": "10:00",
            "mode": "video",
            "message": "Need dosage review for hypertension medication.",
        },
        files={"file_0": ("labs.png", io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "image/png")},
        headers=auth_headers,
    )
    assert res.status_code == 200
    consult = res.json()
    assert consult["consultation_type"] == "prescription"
    assert consult["preferred_date"] == "2026-12-01"
    assert consult["mode"] == "video"
    assert consult["attachments"] == ["labs.png"]

    # Pharmacist responds
    resp = client.post(
        f"/api/v1/doctor/consultations/{consult['id']}/respond",
        json={"status": "accepted", "response": "Confirmed for 10:00 AM video call."},
        headers=pharmacist_auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "accepted"


def test_support_inquiry_submission_and_pharmacist_reply(client, auth_headers, pharmacist_auth_headers):
    res = client.post(
        "/api/v1/content/inquiries",
        json={"message": "Do you deliver to Karen on Sundays?"},
        headers=auth_headers,
    )
    assert res.status_code == 201
    inquiry_id = res.json()["id"]

    assert client.get("/api/v1/content/inquiries", headers=auth_headers).status_code == 403

    q_res = client.get("/api/v1/content/inquiries", headers=pharmacist_auth_headers)
    assert q_res.status_code == 200
    assert any(i["id"] == inquiry_id for i in q_res.json())

    reply_res = client.post(
        f"/api/v1/content/inquiries/{inquiry_id}/respond",
        json={"response": "Yes, Sunday deliveries run 9 AM to 5 PM."},
        headers=pharmacist_auth_headers,
    )
    assert reply_res.status_code == 200
    assert reply_res.json()["status"] == "RESPONDED"


def test_order_idor_blocked(client, db, test_user, auth_headers, pharmacist_auth_headers):
    order = _create_order(db, test_user, Decimal("400.00"))

    # Create a second customer
    other = User(
        email="other@example.com",
        hashed_password=get_password_hash("otherpass123"),
        full_name="Other Customer",
        is_active=True,
    )
    db.add(other)
    db.flush()
    role = db.query(Role).filter(Role.name == "customer").first()
    other.roles.append(role)
    db.commit()
    login_res = client.post("/api/v1/auth/login", json={"email": "other@example.com", "password": "otherpass123"})
    other_headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    # Owner and pharmacist allowed; other customer blocked (403)
    assert client.get(f"/api/v1/orders/{order.id}", headers=auth_headers).status_code == 200
    assert client.get(f"/api/v1/orders/{order.id}", headers=pharmacist_auth_headers).status_code == 200
    assert client.get(f"/api/v1/orders/{order.id}", headers=other_headers).status_code == 403


def test_mock_checkout_blocked_in_production(client, db, test_user, auth_headers, monkeypatch):
    order = _create_order(db, test_user, Decimal("300.00"))
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEMO_MODE", False)

    res = client.post(f"/api/v1/cart/orders/{order.id}/mock-checkout", headers=auth_headers)
    assert res.status_code == 404


def test_card_luhn_and_production_gateway_guard(client, db, test_user, auth_headers, monkeypatch):
    from app.services.card_payment import CardDetector

    assert CardDetector.validate_card_number("4111111111111111") is True
    assert CardDetector.validate_card_number("4111111111111112") is False

    order = _create_order(db, test_user, Decimal("600.00"))
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "PAYMENT_GATEWAY_URL", "")
    res = client.post(
        "/api/v1/payments/card/process",
        json={
            "order_id": order.id,
            "card_number": "4111111111111111",
            "cardholder_name": "Test User",
            "expiry_month": 12,
            "expiry_year": 2029,
            "cvv": "123",
            "amount": 600.00,
        },
        headers=auth_headers,
    )
    assert res.status_code == 503


def test_bcrypt_hashing_and_jwt_logout_revocation(client, db):
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "bcryptuser@example.com", "password": "strongpassword123", "full_name": "Bcrypt User"},
    )
    assert reg.status_code == 201
    user = db.query(User).filter(User.email == "bcryptuser@example.com").first()
    assert user.hashed_password.startswith("$2b$")

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "bcryptuser@example.com", "password": "strongpassword123"},
    )
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    # Logout revokes the token immediately
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_kenya_dpa_export_and_account_erasure(client, db):
    client.post(
        "/api/v1/auth/register",
        json={"email": "dpauser@example.com", "password": "strongpassword123", "full_name": "DPA User"},
    )
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "dpauser@example.com", "password": "strongpassword123"},
    )
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    export_res = client.get("/api/v1/auth/me/export", headers=headers)
    assert export_res.status_code == 200
    assert export_res.json()["profile"]["email"] == "dpauser@example.com"

    erase_res = client.delete("/api/v1/auth/me", headers=headers)
    assert erase_res.status_code == 200
    # Token is revoked and account is deactivated
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_magic_byte_upload_rejects_spoofed_file(client, auth_headers):
    res = client.post(
        "/api/v1/hiv-tests/upload",
        data={
            "test_date": "2026-11-25",
            "facility": "Nairobi Clinic",
            "test_result": "negative",
            "test_type": "rapid",
        },
        files={"file": ("spoofed.pdf", io.BytesIO(b"MZ_NOT_A_REAL_PDF"), "application/pdf")},
        headers=auth_headers,
    )
    assert res.status_code == 400
    assert "does not match" in res.json()["detail"]


def test_products_pagination_cap_and_readiness_headers(client):
    assert client.get("/api/v1/products/?limit=5000").status_code == 422

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"
    assert "Content-Security-Policy" in ready.headers
    assert "X-Request-ID" in ready.headers
