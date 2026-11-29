from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
import uuid

from app.db.base import get_db
from app.schemas.schemas import Order, OrderCreate, OrderStatus
from app.models import models
from app.api.v1.endpoints.auth import get_current_active_user
from app.core.config import settings

router = APIRouter()


def _has_staff_role(user: models.User) -> bool:
    return bool({r.name for r in user.roles} & {"pharmacist", "admin"})


@router.post("/", response_model=Order, status_code=status.HTTP_201_CREATED)
def create_order(
    order: OrderCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_active_user),
):
    if not order.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item")

    total = 0
    has_prescription_item = False
    resolved_items = []

    for item in order.items:
        product = db.query(models.Product).filter(models.Product.id == item.product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
        inv = (
            db.query(models.Inventory)
            .filter(models.Inventory.product_id == item.product_id)
            .with_for_update()
            .first()
        )
        if inv:
            available = inv.quantity_on_hand - inv.reserved_quantity
            if available < item.quantity:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock for {product.name} (available: {available})",
                )
        total += product.price * item.quantity
        if product.is_prescription_required:
            has_prescription_item = True
        resolved_items.append((product, inv, item.quantity))

    new_order = models.Order(
        user_id=current_user.id,
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        status=OrderStatus.PENDING_VERIFICATION.value if has_prescription_item else OrderStatus.AWAITING_PAYMENT.value,
        total_amount=total,
        currency=settings.DEFAULT_CURRENCY,
    )
    db.add(new_order)
    db.flush()

    for product, inv, qty in resolved_items:
        db.add(
            models.OrderItem(
                order_id=new_order.id,
                product_id=product.id,
                quantity=qty,
                unit_price=product.price,
            )
        )
        if inv:
            inv.reserved_quantity += qty

    db.commit()
    db.refresh(new_order)
    return new_order


@router.get("/my-orders", response_model=List[Order])
def get_my_orders(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_active_user),
):
    return (
        db.query(models.Order)
        .filter(models.Order.user_id == current_user.id)
        .order_by(models.Order.created_at.desc())
        .all()
    )


@router.get("/{order_id}", response_model=Order)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_active_user),
):
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.user_id != current_user.id and not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Access denied")
    return order
