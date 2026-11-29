from typing import List, Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.db.base import get_db
from app.schemas.schemas import Category as CategorySchema
from app.models.models import Product, Category, Inventory

router = APIRouter()


class QuizRequest(BaseModel):
    goal: Literal["energy", "immunity", "fitness", "brain", "general"]
    diet: Optional[str] = "balanced"
    activity: Optional[str] = "moderate"
    sleep: Optional[str] = "average"
    age: Optional[str] = "26-40"


_GOAL_KEYWORDS = {
    "energy": ["vitamin b", "iron", "b12", "energy", "multivitamin", "coq10", "vitamin"],
    "immunity": ["vitamin c", "zinc", "vitamin d", "immune", "elderberry", "multivitamin"],
    "fitness": ["protein", "magnesium", "electrolyte", "omega", "calcium", "vitamin d"],
    "brain": ["omega", "fish oil", "magnesium", "b12", "vitamin b", "focus"],
    "general": ["multivitamin", "vitamin", "omega", "zinc", "calcium"],
}

_MODIFIER_KEYWORDS = {
    "vegetarian": ("vitamin b", "iron", "Plant-based diet support"),
    "vegan": ("vitamin b", "vitamin d", "Vegan-friendly micronutrient support"),
    "poor": ("magnesium", "melatonin", "Restorative sleep support"),
    "high": ("magnesium", "electrolyte", "Active recovery support"),
    "60+": ("calcium", "vitamin d", "Bone & joint health support"),
    "41-60": ("omega", "vitamin d", "Cardiovascular & bone support"),
}


@router.post("/recommendations")
def recommend_products(payload: QuizRequest, db: Session = Depends(get_db)):
    """Match all 5 supplement quiz answers against real in-stock OTC products in the catalog."""
    otc_products = (
        db.query(Product)
        .outerjoin(Inventory)
        .outerjoin(Category)
        .options(joinedload(Product.inventory), joinedload(Product.category))
        .filter(Product.is_active == True, Product.is_prescription_required == False)
        .all()
    )

    goal_terms = _GOAL_KEYWORDS[payload.goal]
    extra_notes = []
    extra_terms = []
    for attr in (payload.diet, payload.activity, payload.sleep, payload.age):
        if attr and attr.lower() in _MODIFIER_KEYWORDS:
            k1, k2, note = _MODIFIER_KEYWORDS[attr.lower()]
            extra_terms.extend([k1, k2])
            extra_notes.append(note)

    scored = []
    for p in otc_products:
        avail = (p.inventory.quantity_on_hand - p.inventory.reserved_quantity) if p.inventory else 1
        if avail <= 0:
            continue
        haystack = f"{p.name} {p.description or ''} {p.category.name if p.category else ''}".lower()
        score = 0
        reasons = []
        for term in goal_terms:
            if term in haystack:
                score += 3
                reasons.append(f"Supports your {payload.goal} goal")
                break
        for term in extra_terms:
            if term in haystack:
                score += 2
                break
        if p.category and any(w in p.category.name.lower() for w in ("vitamin", "supplement", "wellness", "nutrition")):
            score += 1
        scored.append((score, avail, p, reasons))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    top = scored[:4]

    recommendations = []
    for score, avail, p, reasons in top:
        reason = reasons[0] if reasons else (extra_notes[0] if extra_notes else f"In-stock OTC option for {payload.goal} wellness")
        recommendations.append({
            "product_id": p.id,
            "name": p.name,
            "description": p.description or "Pharmacist-curated over-the-counter product.",
            "price": float(p.price),
            "category_name": p.category.name if p.category else None,
            "available": avail,
            "reason": reason,
        })

    summary_parts = [f"Goal: {payload.goal}"]
    if payload.diet:
        summary_parts.append(f"Diet: {payload.diet}")
    if payload.activity:
        summary_parts.append(f"Activity: {payload.activity}")
    if payload.sleep:
        summary_parts.append(f"Sleep: {payload.sleep}")
    if payload.age:
        summary_parts.append(f"Age: {payload.age}")

    return {
        "profile_summary": " • ".join(summary_parts),
        "notes": extra_notes,
        "recommendations": recommendations,
    }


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
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    category: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Public product catalog listing with optional category and text search."""
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    )
    q = q.filter(Product.is_active == True)
    if category:
        q = q.filter(Category.name.ilike(f"%{category}%"))
    if search:
        q = q.filter(
            or_(
                Product.name.ilike(f"%{search}%"),
                Product.description.ilike(f"%{search}%"),
            )
        )
    items = q.offset(skip).limit(limit).all()
    return [_product_payload(p) for p in items]


@router.get("/prescription-required")
def list_prescription_products(db: Session = Depends(get_db)):
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.is_prescription_required == True, Product.is_active == True)
    return [_product_payload(p) for p in q.all()]


@router.get("/otc")
def list_otc_products(db: Session = Depends(get_db)):
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.is_prescription_required == False, Product.is_active == True)
    return [_product_payload(p) for p in q.all()]


@router.get("/categories/", response_model=List[CategorySchema])
def list_categories(db: Session = Depends(get_db)):
    """Public product categories listing."""
    return db.query(Category).all()


@router.get("/{product_id}")
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return _product_payload(product)
