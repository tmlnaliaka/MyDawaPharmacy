import uuid
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.base import get_db
from app.schemas.schemas import (
    CartItemCreate,
    CartItemUpdate,
    CartItemResponse,
    CartTotalResponse,
    DiscountApplyRequest,
    DiscountApplyResponse,
    Order as OrderSchema,
    OrderCreate,
    OrderItemCreate,
)
from app.models.models import User, CartItem, Product, Order as OrderModel, OrderItem as OrderItemModel, Inventory, Payment, OrderStatus
from app.api.v1.endpoints.auth import get_current_user, get_current_active_user
from app.services.cart import (
    add_to_cart,
    update_cart_item,
    remove_from_cart,
    clear_cart,
    get_cart_total,
    apply_cart_discount,
    create_order_from_cart,
    mock_checkout,
    _to_decimal,
    TWOPLACES,
)
from app.core.middleware import sanitize_text
from app.services.discounts import validate_discount_code
from app.services import tax as tax_service
from app.core.config import settings

router = APIRouter()


@router.post("/items", response_model=CartItemResponse, status_code=status.HTTP_201_CREATED)
def add_item(item_in: CartItemCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    try:
        product_id = int(sanitize_text(str(item_in.product_id)))
        quantity = int(item_in.quantity)
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Invalid input")
    if quantity <= 0 or quantity > 100:
        raise HTTPException(status_code=422, detail="Quantity must be 1–100")
    try:
        result = add_to_cart(db, current_user.id, product_id, quantity)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    price = _to_decimal(result.product.price) if result.product else Decimal("0")
    return CartItemResponse(
        id=result.id,
        product_id=result.product_id,
        quantity=result.quantity,
        product_name=result.product.name if result.product else "",
        product_price=float(price),
        is_prescription_required=result.product.is_prescription_required if result.product else False,
        subtotal=float((price * result.quantity).quantize(TWOPLACES, rounding=ROUND_HALF_UP)),
    )


@router.put("/items/{item_id}", response_model=CartItemResponse)
def update_item(item_id: int, item_update: CartItemUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    try:
        quantity = int(item_update.quantity)
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Invalid quantity")
    if quantity <= 0 or quantity > 100:
        raise HTTPException(status_code=422, detail="Quantity must be 1–100")
    try:
        result = update_cart_item(db, current_user.id, item_id, quantity)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    price = _to_decimal(result.product.price) if result.product else Decimal("0")
    return CartItemResponse(
        id=result.id,
        product_id=result.product_id,
        quantity=result.quantity,
        product_name=result.product.name if result.product else "",
        product_price=float(price),
        is_prescription_required=result.product.is_prescription_required if result.product else False,
        subtotal=float((price * result.quantity).quantize(TWOPLACES, rounding=ROUND_HALF_UP)),
    )


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    item = db.query(CartItem).filter(CartItem.id == item_id, CartItem.user_id == current_user.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Cart item not found")
    db.delete(item)
    db.commit()
    return None


@router.get("/", response_model=CartTotalResponse)
def get_cart(discount_code: Optional[str] = None, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    code = sanitize_text(discount_code) if discount_code else None
    try:
        totals = get_cart_total(db, current_user.id, discount_code=code)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return CartTotalResponse(**totals)


@router.post("/apply-discount", response_model=DiscountApplyResponse)
def apply_discount(req: DiscountApplyRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    req.code = sanitize_text(req.code)
    try:
        totals = apply_cart_discount(db, current_user.id, req.code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return DiscountApplyResponse(
        code=totals["discount_code"],
        discount_amount=totals["discount_amount"],
        new_total=totals["total"],
    )


@router.delete("/", status_code=status.HTTP_204_NO_CONTENT)
def clear_cart_endpoint(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    clear_cart(db, current_user.id)
    db.commit()
    return None


@router.post("/checkout", status_code=status.HTTP_201_CREATED)
def checkout(order_in: OrderCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    notes = sanitize_text(order_in.notes) if order_in.notes else None
    try:
        order = create_order_from_cart(db, current_user.id, order_in, notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    db.refresh(order)
    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "total_amount": float(order.total_amount),
        "currency": order.currency,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "items": [{
            "id": item.id,
            "product_id": item.product_id,
            "quantity": item.quantity,
            "unit_price": float(item.unit_price),
            "product_name": item.product.name if item.product else "Unknown",
        } for item in order.items],
    }


def _status_value(status):
    return status.value if hasattr(status, "value") else str(status)


@router.post("/orders/{order_id}/mock-checkout")
def mock_checkout_order(order_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if settings.ENVIRONMENT.lower() == "production" and not settings.DEMO_MODE:
        raise HTTPException(status_code=404, detail="Not found")
    order = db.query(OrderModel).filter(OrderModel.id == order_id, OrderModel.user_id == current_user.id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if _status_value(order.status) not in (
        OrderStatus.AWAITING_PAYMENT.value,
        OrderStatus.PENDING_VERIFICATION.value,
    ):
        raise HTTPException(status_code=400, detail=f"Cannot checkout in status {_status_value(order.status)}")
    try:
        payment = mock_checkout(db, order)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    db.refresh(order)
    return {
        "order_number": order.order_number,
        "order_id": order.id,
        "status": order.status,
        "payment_status": payment.status,
        "transaction_id": payment.transaction_id,
        "total": float(order.total_amount),
        "message": "Mock checkout successful",
    }
