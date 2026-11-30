from typing import List, Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_roles
from app.core.cache import catalog_cache
from app.core.middleware import sanitize_text
from app.db.base import get_db
from app.schemas.schemas import Category as CategorySchema
from app.models.models import Product, Category, Inventory, User
from app.services.audit import create_audit_log

router = APIRouter()
_require_staff = require_roles("pharmacist", "admin", detail="Staff authorization required")


class ProductCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    price: float = Field(..., gt=0)
    sku: str = Field(..., min_length=2, max_length=100)
    category_id: Optional[int] = None
    is_prescription_required: bool = False
    dosage_form: Optional[str] = Field(default=None, max_length=100)
    strength: Optional[str] = Field(default=None, max_length=100)
    initial_stock: int = Field(default=0, ge=0)
    reorder_level: int = Field(default=10, ge=0)


class ProductUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    price: Optional[float] = Field(default=None, gt=0)
    sku: Optional[str] = Field(default=None, min_length=2, max_length=100)
    category_id: Optional[int] = None
    is_prescription_required: Optional[bool] = None
    dosage_form: Optional[str] = Field(default=None, max_length=100)
    strength: Optional[str] = Field(default=None, max_length=100)
    is_active: Optional[bool] = None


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
    sort_by: Literal["name", "price", "created_at"] = "name",
    sort_order: Literal["asc", "desc"] = "asc",
    db: Session = Depends(get_db),
):
    """Public product catalog listing with optional category, text search, and sorting."""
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
    sort_col = {
        "name": Product.name,
        "price": Product.price,
        "created_at": Product.created_at,
    }[sort_by]
    q = q.order_by(desc(sort_col) if sort_order == "desc" else asc(sort_col), Product.id.asc())
    items = q.offset(skip).limit(limit).all()
    return [_product_payload(p) for p in items]


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_staff),
):
    """Create a product and its initial inventory record atomically (staff/admin only)."""
    clean_sku = sanitize_text(payload.sku).strip()
    if db.query(Product).filter(Product.sku == clean_sku).first():
        raise HTTPException(status_code=409, detail=f"SKU '{clean_sku}' already exists")

    product = Product(
        name=sanitize_text(payload.name).strip(),
        description=sanitize_text(payload.description).strip() if payload.description else None,
        price=payload.price,
        sku=clean_sku,
        category_id=payload.category_id,
        is_prescription_required=payload.is_prescription_required,
        dosage_form=sanitize_text(payload.dosage_form).strip() if payload.dosage_form else None,
        strength=sanitize_text(payload.strength).strip() if payload.strength else None,
        is_active=True,
    )
    db.add(product)
    db.flush()

    inv = Inventory(
        product_id=product.id,
        quantity_on_hand=payload.initial_stock,
        reserved_quantity=0,
        reorder_level=payload.reorder_level,
    )
    db.add(inv)
    create_audit_log(db, current_user.id, "PRODUCT_CREATED", "products", product.id, None, {"sku": clean_sku, "price": payload.price})
    db.commit()
    db.refresh(product)
    return _product_payload(product)


@router.put("/{product_id}")
def update_product(
    product_id: int,
    payload: ProductUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_staff),
):
    """Update product fields (staff/admin only)."""
    product = db.query(Product).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    if payload.sku is not None:
        clean_sku = sanitize_text(payload.sku).strip()
        dup = db.query(Product).filter(Product.sku == clean_sku, Product.id != product_id).first()
        if dup:
            raise HTTPException(status_code=409, detail=f"SKU '{clean_sku}' already exists")
        product.sku = clean_sku
    if payload.name is not None:
        product.name = sanitize_text(payload.name).strip()
    if payload.description is not None:
        product.description = sanitize_text(payload.description).strip()
    if payload.price is not None:
        product.price = payload.price
    if payload.category_id is not None:
        product.category_id = payload.category_id
    if payload.is_prescription_required is not None:
        product.is_prescription_required = payload.is_prescription_required
    if payload.dosage_form is not None:
        product.dosage_form = sanitize_text(payload.dosage_form).strip()
    if payload.strength is not None:
        product.strength = sanitize_text(payload.strength).strip()
    if payload.is_active is not None:
        product.is_active = payload.is_active

    create_audit_log(db, current_user.id, "PRODUCT_UPDATED", "products", product.id, None, payload.model_dump(exclude_none=True))
    db.commit()
    db.refresh(product)
    return _product_payload(product)


@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_staff),
):
    """Soft-delete product (is_active=False) so historical order items remain intact."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product.is_active = False
    create_audit_log(db, current_user.id, "PRODUCT_DEACTIVATED", "products", product.id, None, {"is_active": False})
    db.commit()
    return {"message": "Product deactivated", "id": product.id}


@router.get("/prescription-required")
def list_prescription_products(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.is_prescription_required == True, Product.is_active == True).limit(limit)
    return [_product_payload(p) for p in q.all()]


@router.get("/otc")
def list_otc_products(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(Product).outerjoin(Inventory).outerjoin(Category).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.is_prescription_required == False, Product.is_active == True).limit(limit)
    return [_product_payload(p) for p in q.all()]


@router.get("/categories/", response_model=List[CategorySchema])
def list_categories(response: Response, db: Session = Depends(get_db)):
    """Public product categories listing (cached in-process for 60s)."""
    response.headers["Cache-Control"] = "public, max-age=60"
    cache_key = f"categories:{id(db.get_bind())}"
    cached = catalog_cache.get(cache_key)
    if cached is not None:
        return cached
    rows = db.query(Category).all()
    serialized = [{"id": c.id, "name": c.name, "description": c.description} for c in rows]
    catalog_cache.set(cache_key, serialized, ttl=60.0)
    return serialized


@router.get("/{product_id}")
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).options(
        joinedload(Product.inventory),
        joinedload(Product.category),
    ).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return _product_payload(product)
