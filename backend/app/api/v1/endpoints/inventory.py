from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.db.base import get_db
from app.models.models import User, Inventory, Product
from app.api.v1.endpoints.auth import get_current_active_user
from app.services.audit import create_audit_log

router = APIRouter()


class InventoryAdjustRequest(BaseModel):
    quantity_on_hand: Optional[int] = Field(default=None, ge=0)
    reorder_level: Optional[int] = Field(default=None, ge=0)


@router.get("/", response_model_exclude_none=True)
def list_inventory(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    roles = [r.name for r in current_user.roles]
    if "pharmacist" not in roles and "admin" not in roles:
        raise HTTPException(status_code=403, detail="Unauthorized")
    inv_items = db.query(Inventory).all()
    return [{
        "product_id": inv.product_id,
        "product_name": inv.product.name if inv.product else "Unknown",
        "quantity_on_hand": inv.quantity_on_hand,
        "reserved_quantity": inv.reserved_quantity,
        "reorder_level": inv.reorder_level,
    } for inv in inv_items]


@router.get("/low-stock", response_model_exclude_none=True)
def get_low_stock(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if "pharmacist" not in [r.name for r in current_user.roles] and "admin" not in [r.name for r in current_user.roles]:
        raise HTTPException(status_code=403, detail="Unauthorized")
    low_stock_items = db.query(Inventory).all()
    return [
        {
            "product_id": inv.product_id,
            "product_name": inv.product.name if inv.product else "Unknown",
            "quantity_on_hand": inv.quantity_on_hand,
            "reserved_quantity": inv.reserved_quantity,
            "available": inv.quantity_on_hand - inv.reserved_quantity,
            "reorder_level": inv.reorder_level,
        }
        for inv in low_stock_items
        if inv.reorder_level > 0 and (inv.quantity_on_hand - inv.reserved_quantity) <= inv.reorder_level
    ]


@router.get("/{product_id}", response_model_exclude_none=True)
def get_inventory(product_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    roles = [r.name for r in current_user.roles]
    if "pharmacist" not in roles and "admin" not in roles:
        raise HTTPException(status_code=403, detail="Unauthorized")
    inv = db.query(Inventory).filter(Inventory.product_id == product_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory not found")
    product = db.query(Product).filter(Product.id == product_id).first()
    return {
        "product_id": inv.product_id,
        "product_name": product.name if product else "Unknown",
        "quantity_on_hand": inv.quantity_on_hand,
        "reserved_quantity": inv.reserved_quantity,
        "available": inv.quantity_on_hand - inv.reserved_quantity,
        "reorder_level": inv.reorder_level,
    }


@router.patch("/{product_id}")
def adjust_inventory(
    product_id: int,
    payload: InventoryAdjustRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Adjust inventory quantity_on_hand and/or reorder_level (staff/admin only)."""
    roles = {r.name for r in current_user.roles}
    if "pharmacist" not in roles and "admin" not in roles:
        raise HTTPException(status_code=403, detail="Unauthorized")

    inv = db.query(Inventory).filter(Inventory.product_id == product_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory not found")

    old_values = {"quantity_on_hand": inv.quantity_on_hand, "reorder_level": inv.reorder_level}
    if payload.quantity_on_hand is not None:
        if payload.quantity_on_hand < inv.reserved_quantity:
            raise HTTPException(
                status_code=400,
                detail=f"quantity_on_hand ({payload.quantity_on_hand}) cannot be less than reserved_quantity ({inv.reserved_quantity})",
            )
        inv.quantity_on_hand = payload.quantity_on_hand
    if payload.reorder_level is not None:
        inv.reorder_level = payload.reorder_level

    new_values = {"quantity_on_hand": inv.quantity_on_hand, "reorder_level": inv.reorder_level}
    create_audit_log(db, current_user.id, "INVENTORY_ADJUSTED", "inventory", product_id, old_values, new_values)
    db.commit()
    db.refresh(inv)
    product = db.query(Product).filter(Product.id == product_id).first()
    return {
        "product_id": inv.product_id,
        "product_name": product.name if product else "Unknown",
        "quantity_on_hand": inv.quantity_on_hand,
        "reserved_quantity": inv.reserved_quantity,
        "available": inv.quantity_on_hand - inv.reserved_quantity,
        "reorder_level": inv.reorder_level,
    }
