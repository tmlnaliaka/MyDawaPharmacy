from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.base import get_db
from app.models.models import User, Inventory, Product
from app.api.v1.endpoints.auth import get_current_active_user

router = APIRouter()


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
