"""Shared validation helpers for payment endpoints."""
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Order

PAYABLE_STATUSES = ("AWAITING_PAYMENT", "PENDING_VERIFICATION")


def status_val(status_obj) -> str:
    return status_obj.value if hasattr(status_obj, "value") else str(status_obj)


def validate_order_amount(order: Order, requested_amount: Optional[float]) -> float:
    """Enforce server-side order.total_amount and reject price tampering."""
    expected = round(float(order.total_amount), 2)
    if requested_amount is not None and abs(round(float(requested_amount), 2) - expected) > 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"Amount mismatch: expected {expected:.2f} {settings.DEFAULT_CURRENCY}",
        )
    return expected


def get_payable_user_order(
    db: Session,
    order_id: int,
    user_id: int,
    action_label: str = "process payment for",
) -> Order:
    """Fetch a user-owned order and verify it is in a payable status."""
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == user_id,
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order_status = status_val(order.status)
    if order_status not in PAYABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot {action_label} order in status: {order_status}",
        )
    return order
