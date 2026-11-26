import uuid
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models.models import (
    CartItem,
    Order,
    OrderItem,
    Product,
    Inventory,
    Payment,
    User,
    OrderStatus,
)
from app.schemas.schemas import (
    CartItemBase,
    CartTotalResponse,
    OrderCreate,
    OrderItemCreate,
)
from app.core.config import settings
from app.services import discounts as discount_service
from app.services import tax as tax_service

TWOPLACES = Decimal("0.01")


def _to_decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def _get_cart_items(db: Session, user_id: int) -> List[CartItem]:
    return list(db.query(CartItem).filter(CartItem.user_id == user_id).all())


def _build_cart_response(db: Session, items: List[CartItem], discount_code: Optional[str] = None) -> dict:
    subtotal = Decimal("0")
    response_items = []
    for item in items:
        price = _to_decimal(item.product.price)
        qty = _to_decimal(item.quantity)
        line_total = (price * qty).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
        subtotal += line_total
        response_items.append(
            {
                "id": item.id,
                "product_id": item.product_id,
                "quantity": item.quantity,
                "product_name": item.product.name,
                "product_price": float(price),
                "is_prescription_required": item.product.is_prescription_required,
                "subtotal": float(line_total),
            }
        )

    discount_amount = Decimal("0")
    if discount_code:
        try:
            discount_rate = _to_decimal(discount_service.validate_discount_code(discount_code.strip()))
            discount_amount = (subtotal * discount_rate).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
        except ValueError:
            discount_amount = Decimal("0")

    tax_rate = Decimal(str(settings.TAX_RATE)).quantize(TWOPLACES)
    taxable = max(subtotal - discount_amount, Decimal("0"))
    tax_amount = tax_service.calculate_tax(taxable, rate=tax_rate)
    total = (subtotal - discount_amount + tax_amount).quantize(TWOPLACES, rounding=ROUND_HALF_UP)

    return {
        "items": response_items,
        "subtotal": float(subtotal),
        "discount_code": discount_code,
        "discount_amount": float(discount_amount),
        "tax_rate": float(tax_rate),
        "tax_amount": float(tax_amount),
        "total": float(total),
        "item_count": sum(i.quantity for i in items),
    }


def get_user_cart(db: Session, user_id: int) -> List[CartItem]:
    return _get_cart_items(db, user_id)


def add_to_cart(db: Session, user_id: int, product_id: int, quantity: int) -> CartItem:
    product = db.get(Product, product_id)
    if not product or not product.is_active:
        raise ValueError(f"Product {product_id} not available")
    existing = db.query(CartItem).filter(CartItem.user_id == user_id, CartItem.product_id == product_id).first()
    if existing:
        existing.quantity += quantity
        db.add(existing)
        return existing
    cart_item = CartItem(user_id=user_id, product_id=product_id, quantity=quantity)
    db.add(cart_item)
    db.flush()
    db.refresh(cart_item)
    return cart_item


def update_cart_item(db: Session, user_id: int, item_id: int, quantity: int) -> CartItem:
    item = db.query(CartItem).filter(CartItem.user_id == user_id, CartItem.id == item_id).first()
    if not item:
        raise ValueError("Cart item not found")
    item.quantity = quantity
    db.add(item)
    db.flush()
    db.refresh(item)
    return item


def remove_from_cart(db: Session, user_id: int, product_id: int) -> bool:
    item = db.query(CartItem).filter(CartItem.user_id == user_id, CartItem.product_id == product_id).first()
    if not item:
        return False
    db.delete(item)
    db.flush()
    return True


def clear_cart(db: Session, user_id: int) -> int:
    items = _get_cart_items(db, user_id)
    count = 0
    for item in items:
        db.delete(item)
        count += 1
    db.flush()
    return count


def get_cart_total(db: Session, user_id: int, discount_code: Optional[str] = None) -> dict:
    items = _get_cart_items(db, user_id)
    return _build_cart_response(db, items, discount_code)


def apply_cart_discount(db: Session, user_id: int, code: str) -> dict:
    items = _get_cart_items(db, user_id)
    if not items:
        raise ValueError("Cart is empty")
    code = code.strip()
    discount_service.validate_discount_code(code)
    return _build_cart_response(db, items, discount_code=code)


def create_order_from_cart(db: Session, user_id: int, order_data: OrderCreate, discount_code: Optional[str] = None) -> Order:
    subtotal = Decimal("0")
    has_pom = False
    order_items_to_create = []

    for oi in order_data.items:
        product = db.get(Product, oi.product_id)
        if not product or not product.is_active:
            raise ValueError(f"Product {oi.product_id} not available")
        if oi.quantity > 100:
            raise ValueError(f"Quantity {oi.quantity} exceeds max per item (100)")
        price = _to_decimal(product.price)
        qty = _to_decimal(oi.quantity)
        line_total = (price * qty).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
        subtotal += line_total
        if product.is_prescription_required:
            has_pom = True

        inv = db.query(Inventory).filter(Inventory.product_id == oi.product_id).first()
        if inv and (inv.quantity_on_hand - inv.reserved_quantity) < oi.quantity:
            raise ValueError(f"Insufficient stock for {product.name}")

        order_items_to_create.append((product, oi.quantity, line_total))

    discount_rate = Decimal("0")
    if discount_code:
        try:
            discount_rate = _to_decimal(discount_service.validate_discount_code(discount_code.strip()))
        except ValueError:
            discount_rate = Decimal("0")

    discount_amount = (subtotal * discount_rate).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    taxable = max(subtotal - discount_amount, Decimal("0"))
    tax_rate = Decimal(str(settings.TAX_RATE)).quantize(TWOPLACES)
    tax_amount = tax_service.calculate_tax(taxable, rate=tax_rate)
    total_amount = (subtotal - discount_amount + tax_amount).quantize(TWOPLACES, rounding=ROUND_HALF_UP)

    raw_status = OrderStatus.PENDING_VERIFICATION if has_pom else OrderStatus.AWAITING_PAYMENT
    status_str = raw_status.value if isinstance(raw_status, OrderStatus) else raw_status

    order = Order(
        user_id=user_id,
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        status=status_str,
        total_amount=total_amount,
        discount_code=discount_code.strip() if discount_code else None,
        discount_amount=discount_amount,
        tax_amount=tax_amount,
        currency=settings.DEFAULT_CURRENCY,
    )
    db.add(order)
    db.flush()

    for product, qty, line_total in order_items_to_create:
        oi = OrderItem(
            order_id=order.id,
            product_id=product.id,
            quantity=qty,
            unit_price=product.price,
        )
        db.add(oi)
        inv = db.query(Inventory).filter(Inventory.product_id == product.id).first()
        if inv:
            inv.reserved_quantity += qty

    clear_cart(db, user_id)
    db.flush()
    db.refresh(order)
    return order


def mock_checkout(db: Session, order: Order, payment_method: str = "mock_gateway") -> Payment:
    """Legacy mock checkout - use new payment services instead"""
    from app.models.models import PaymentMethodType, PaymentStatus
    
    raw_status = order.status
    status_value = raw_status.value if isinstance(raw_status, OrderStatus) else raw_status
    allowed = {s.value for s in OrderStatus}
    if status_value not in allowed:
        raise ValueError(f"Cannot checkout order in status {status_value}")

    txn_id = f"TXN-{uuid.uuid4().hex[:16].upper()}"
    
    # Map string payment method to enum
    try:
        if payment_method.upper() == "MPESA":
            pm_type = PaymentMethodType.MPESA
        elif payment_method.upper() == "CARD":
            pm_type = PaymentMethodType.CARD
        elif payment_method.upper() in ["CASH_ON_DELIVERY", "COD"]:
            pm_type = PaymentMethodType.CASH_ON_DELIVERY
        else:
            pm_type = PaymentMethodType.BANK_TRANSFER
    except:
        pm_type = PaymentMethodType.BANK_TRANSFER
    
    payment = Payment(
        order_id=order.id,
        amount=order.total_amount,
        payment_method=pm_type,
        transaction_id=txn_id,
        status=PaymentStatus.SUCCESS,
    )
    db.add(payment)

    order.status = OrderStatus.PAID_AWAITING_DISPATCH.value

    for oi in order.items:
        inv = db.query(Inventory).filter(Inventory.product_id == oi.product_id).first()
        if inv:
            inv.reserved_quantity = max(inv.reserved_quantity - oi.quantity, 0)
            inv.quantity_on_hand = max(inv.quantity_on_hand - oi.quantity, 0)

    db.flush()
    db.refresh(payment)
    return payment
