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
