from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from datetime import datetime
import uuid
from app.db.base import get_db
from app.schemas.schemas import Order, OrderCreate, OrderStatus
from app.models import models
from app.api.v1.endpoints.auth import oauth2_scheme, get_current_user
from app.core.config import settings
from jose import jwt

router = APIRouter()

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = int(payload.get("sub"))
    except:
        raise HTTPException(status_code=401, detail="Invalid token")
    return db.query(models.User).filter(models.User.id == user_id).first()

@router.post("/", response_model=Order)
def create_order(order: OrderCreate, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    total = 0
    has_prescription_item = False
    
    for item in order.items:
        product = db.query(models.Product).filter(models.Product.id == item.product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
        total += product.price * item.quantity
        if product.is_prescription_required:
            has_prescription_item = True
    
    new_order = models.Order(
        user_id=current_user.id,
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        status=OrderStatus.PENDING_VERIFICATION.value if has_prescription_item else OrderStatus.AWAITING_PAYMENT.value,
        total_amount=total
    )
    db.add(new_order)
    db.commit()
    db.refresh(new_order)
    
    for item in order.items:
        product = db.query(models.Product).filter(models.Product.id == item.product_id).first()
        order_item = models.OrderItem(
            order_id=new_order.id,
            product_id=item.product_id,
            quantity=item.quantity,
            unit_price=product.price
        )
        db.add(order_item)
        if has_prescription_item:
            inv = db.query(models.Inventory).filter(models.Inventory.product_id == item.product_id).first()
            if inv:
                inv.reserved_quantity += item.quantity
    db.commit()
    return new_order

@router.get("/my-orders", response_model=List[Order])
def get_my_orders(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    return db.query(models.Order).filter(models.Order.user_id == current_user.id).all()

@router.get("/{order_id}", response_model=Order)
def get_order(order_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order