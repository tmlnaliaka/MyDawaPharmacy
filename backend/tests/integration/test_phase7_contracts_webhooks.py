from app.core.config import settings
from app.models.models import (
    Inventory,
    MpesaTransaction,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentMethodType,
    PaymentStatus,
)
from app.services.mpesa import MpesaService


def _setup_mpesa_order(db, user, product, mr_id: str, cr_id: str, qty: int = 2):
    inv = db.query(Inventory).filter(Inventory.product_id == product.id).first()
    inv.quantity_on_hand = 50
    inv.reserved_quantity = qty

    order = Order(
        user_id=user.id,
        order_number=f"ORD-{cr_id}",
        status=OrderStatus.AWAITING_PAYMENT,
        total_amount=float(product.price) * qty,
    )
    db.add(order)
    db.flush()

    db.add(OrderItem(order_id=order.id, product_id=product.id, quantity=qty, unit_price=float(product.price)))
    payment = Payment(
        order_id=order.id,
        amount=float(product.price) * qty,
        payment_method=PaymentMethodType.MPESA,
        transaction_id=cr_id,
        status=PaymentStatus.PENDING,
    )
    db.add(payment)
    db.flush()

    txn = MpesaTransaction(
        payment_id=payment.id,
        merchant_request_id=mr_id,
        checkout_request_id=cr_id,
        phone_number="254712345678",
    )
    db.add(txn)
    db.commit()
    return order, payment, txn, inv


def test_mpesa_callback_integer_zero_succeeds_and_is_idempotent(db, test_user, sample_product):
    """Safaricom sends integer ResultCode=0; duplicate callbacks must not double-deduct stock."""
    order, payment, txn, inv = _setup_mpesa_order(db, test_user, sample_product, "MR-IDEM-1", "CR-IDEM-1", qty=3)

    payload = {
        "Body": {
            "stkCallback": {
                "MerchantRequestID": "MR-IDEM-1",
                "CheckoutRequestID": "CR-IDEM-1",
                "ResultCode": 0,  # Integer 0 as sent by real Daraja API
                "ResultDesc": "The service request is processed successfully.",
            }
        }
    }

    svc = MpesaService()
    assert svc.process_callback(payload, db) is True
    db.refresh(payment)
    db.refresh(order)
    db.refresh(inv)
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.webhook_received is True
    assert order.status == OrderStatus.PAID_AWAITING_DISPATCH
    assert inv.quantity_on_hand == 47
    assert inv.reserved_quantity == 0

    # Replay the exact same webhook -> must be idempotent (no second deduction!)
    assert svc.process_callback(payload, db) is True
    db.refresh(inv)
    assert inv.quantity_on_hand == 47, "Duplicate webhook double-deducted inventory!"


def test_mpesa_callback_failure_marks_failed_and_preserves_stock(db, test_user, sample_product):
    order, payment, txn, inv = _setup_mpesa_order(db, test_user, sample_product, "MR-FAIL-1", "CR-FAIL-1", qty=2)

    payload = {
        "Body": {
            "stkCallback": {
                "MerchantRequestID": "MR-FAIL-1",
                "CheckoutRequestID": "CR-FAIL-1",
                "ResultCode": 1032,
                "ResultDesc": "Request cancelled by user",
            }
        }
    }

    svc = MpesaService()
    assert svc.process_callback(payload, db) is True
    db.refresh(payment)
    db.refresh(inv)
    assert payment.status == PaymentStatus.FAILED
    assert payment.failed_reason == "Request cancelled by user"
    assert payment.webhook_received is True
    assert inv.quantity_on_hand == 50


def test_mpesa_callback_secret_signature_enforced(client, monkeypatch):
    monkeypatch.setattr(settings, "MPESA_CALLBACK_SECRET", "super-secret-callback-key")
    payload = {"Body": {"stkCallback": {"MerchantRequestID": "X", "CheckoutRequestID": "Y", "ResultCode": 0}}}

    # Missing secret -> 403
    assert client.post("/api/v1/payments/mpesa/callback", json=payload).status_code == 403
    # Wrong secret -> 403
    assert client.post(
        "/api/v1/payments/mpesa/callback",
        json=payload,
        headers={"X-Mpesa-Callback-Secret": "wrong-key"},
    ).status_code == 403
    # Correct secret -> 200
    assert client.post(
        "/api/v1/payments/mpesa/callback",
        json=payload,
        headers={"X-Mpesa-Callback-Secret": "super-secret-callback-key"},
    ).status_code == 200


def test_core_api_response_and_error_contracts(client, sample_product):
    # Products contract
    prods = client.get("/api/v1/products/").json()
    assert isinstance(prods, list) and len(prods) >= 1
    p = prods[0]
    for key in ("id", "name", "price", "is_prescription_required", "sku", "inventory"):
        assert key in p
    assert isinstance(p["price"], (int, float))

    # Payment methods contract
    pm = client.get("/api/v1/payments/methods").json()
    assert "currency" in pm and "payment_methods" in pm

    # Public config contract
    cfg = client.get("/api/v1/content/config").json()
    assert set(("demo_mode", "currency", "environment")).issubset(cfg.keys())

    # Standardized error shape {"detail": ...}
    r404 = client.get("/api/v1/does-not-exist")
    assert r404.status_code == 404
    assert "detail" in r404.json()
