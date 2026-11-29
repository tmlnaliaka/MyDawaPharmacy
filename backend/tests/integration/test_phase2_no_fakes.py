from datetime import datetime, timedelta
import pytest
from app.models.models import Order, OrderStatus, Payment, PaymentMethodType, PaymentStatus
from app.services.card_payment import CardPaymentService
from app.services.payment import PaymentRetryService


def test_supplement_quiz_recommendations_uses_real_products(client, sample_product):
    """POST /api/v1/products/recommendations evaluates all 5 quiz fields against real DB products."""
    res = client.post(
        "/api/v1/products/recommendations",
        json={
            "goal": "immunity",
            "diet": "vegetarian",
            "activity": "moderate",
            "sleep": "poor",
            "age": "26-40",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert "recommendations" in data
    assert len(data["recommendations"]) >= 1
    assert "profile_summary" in data
    first = data["recommendations"][0]
    assert "product_id" in first
    assert "name" in first
    assert "price" in first
    assert "reason" in first
    assert isinstance(first["product_id"], int)


def test_supplement_quiz_rejects_invalid_goal(client, sample_product):
    res = client.post(
        "/api/v1/products/recommendations",
        json={"goal": "invalid_goal_xyz", "diet": "balanced", "activity": "low", "sleep": "good", "age": "18-25"},
    )
    assert res.status_code == 422


def test_mock_checkout_endpoint_removed(client, db, test_user, auth_headers):
    """Legacy /mock-checkout endpoint must not exist in any environment."""
    order = Order(
        user_id=test_user.id,
        order_number="ORD-MOCK-GONE",
        status=OrderStatus.AWAITING_PAYMENT,
        total_amount=50.0,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    res = client.post(f"/api/v1/cart/orders/{order.id}/mock-checkout", headers=auth_headers)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_card_payment_fails_closed_in_production_without_gateway(db, test_user):
    """CardPaymentService must refuse simulated approval when ENVIRONMENT=production."""
    svc = CardPaymentService()
    svc.environment = "production"
    svc.secret_key = ""

    order = Order(
        user_id=test_user.id,
        order_number="ORD-PROD-CARD",
        status=OrderStatus.AWAITING_PAYMENT,
        total_amount=100.0,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    with pytest.raises(Exception, match="Card payment gateway is not configured"):
        await svc.process_card_payment(
            order_id=order.id,
            card_number="4111111111111111",
            cardholder_name="Test User",
            expiry_month=12,
            expiry_year=2029,
            cvv="123",
            amount=100.0,
            save_card=False,
            user=test_user,
            db=db,
        )


@pytest.mark.asyncio
async def test_card_payment_retry_does_not_simulate_success(db, test_user):
    """Retrying a failed card payment must not blindly mark the payment as SUCCESS."""
    order = Order(
        user_id=test_user.id,
        order_number="ORD-RETRY-CARD",
        status=OrderStatus.AWAITING_PAYMENT,
        total_amount=100.0,
    )
    db.add(order)
    db.flush()

    payment = Payment(
        order_id=order.id,
        amount=100.0,
        payment_method=PaymentMethodType.CARD,
        transaction_id="TXN-FAIL-RETRY-1",
        status=PaymentStatus.FAILED,
        retry_count=0,
        created_at=datetime.now() - timedelta(minutes=10),
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)

    svc = PaymentRetryService()
    with pytest.raises(ValueError, match="re-submit"):
        await svc.retry_payment(payment.id, db)

    db.refresh(payment)
    assert payment.status != PaymentStatus.SUCCESS
