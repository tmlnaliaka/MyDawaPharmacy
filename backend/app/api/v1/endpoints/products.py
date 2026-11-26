from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from app.db.base import get_db
from app.schemas.schemas import (
    Category as CategorySchema,
)
from app.models.models import User, Product, Category, Inventory
from app.api.v1.endpoints.auth import get_current_user

router = APIRouter()


def _inventory_payload(inventory: Inventory | None) -> dict | None:
    if not inventory:
        return None
    return {
        "quantity_on_hand": inventory.quantity_on_hand,
        "reserved_quantity": inventory.reserved_quantity,
        "reorder_level": inventory.reorder_level,
        "available": inventory.quantity_on_hand - inventory.reserved_quantity,
    }


def _product_payload(product: Product) -> dict:
    return {
        "id": product.id,
        "name": product.name,
        "description": product.description,
        "price": float(product.price),
        "is_prescription_required": product.is_prescription_required,
        "dosage_form": product.dosage_form,
        "strength": product.strength,
        "sku": product.sku,
        "is_active": product.is_active,
        "category_id": product.category_id,
        "category_name": product.category.name if product.category else None,
        "inventory": _inventory_payload(product.inventory),
    }


@router.get("/")
def list_products(
    skip: int = 0,
    limit: int = 100,
    category: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    )
    q = q.filter(Product.is_active == True)
    if category:
        q = q.filter(Category.name.ilike(f"%{category}%"))
    if search:
        q = q.filter(Product.name.ilike(f"%{search}%"))
    items = q.offset(skip).limit(limit).all()
    return [_product_payload(p) for p in items]


@router.get("/prescription-required")
def list_prescription_products(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.is_prescription_required == True, Product.is_active == True)
    return [_product_payload(p) for p in q.all()]


@router.get("/otc")
def list_otc_products(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.is_prescription_required == False, Product.is_active == True)
    return [_product_payload(p) for p in q.all()]


@router.get("/{product_id}")
def get_product(product_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    product = db.query(Product).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return _product_payload(product)


@router.get("/categories/", response_model=List[CategorySchema])
def list_categories(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.query(Category).all()
