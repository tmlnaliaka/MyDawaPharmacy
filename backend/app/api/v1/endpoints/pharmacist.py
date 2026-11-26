from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from app.models.models import OrderStatus, Prescription, OrderItem, Order, User, Role, VerificationStatus, AuditLog, Inventory
from app.api.v1.endpoints.auth import get_current_user, get_current_active_user
from app.services.audit import create_audit_log
from app.db.base import get_db
from app.schemas.schemas import OrderVerification

router = APIRouter()


def _get_user_roles(user: User) -> list[str]:
    return [r.name for r in user.roles]


def _status_value(status):
    return status.value if hasattr(status, "value") else str(status)


@router.get("/list")
def list_pharmacists(db: Session = Depends(get_db)):
    """Public endpoint returning available pharmacists with contact info."""
    role = db.query(Role).filter(Role.name == "pharmacist").first()
    if not role:
        return []
    pharmacists = [
        u for u in role.users if u.is_active
    ]
    return [{
        "id": u.id,
        "full_name": u.full_name,
        "email": u.email,
        "phone": u.phone or "+254 700 000 000",
    } for u in pharmacists]


@router.get("/pending-orders")
def get_pending_orders(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if "pharmacist" not in _get_user_roles(current_user) and "admin" not in _get_user_roles(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    orders = (
        db.query(Order)
        .options(joinedload(Order.user))
        .filter(Order.status == OrderStatus.PENDING_VERIFICATION.value)
        .order_by(Order.created_at.asc())
        .all()
    )
    return [{
        "id": o.id,
        "order_number": o.order_number,
        "status": _status_value(o.status),
        "user_id": o.user_id,
        "customer_name": o.user.full_name if o.user else "Unknown",
        "total_amount": float(o.total_amount),
        "created_at": o.created_at.isoformat() if o.created_at else None,
    } for o in orders]


@router.get("/inventory/low-stock")
def get_low_stock(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if "pharmacist" not in _get_user_roles(current_user) and "admin" not in _get_user_roles(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    inv_items = db.query(Inventory).all()
    low_stock = []
    for inv in inv_items:
        available = inv.quantity_on_hand - inv.reserved_quantity
        if available <= inv.reorder_level and inv.reorder_level > 0:
            low_stock.append({
                "product_id": inv.product_id,
                "product_name": inv.product.name if inv.product else "Unknown",
                "quantity_on_hand": inv.quantity_on_hand,
                "reserved_quantity": inv.reserved_quantity,
                "available": available,
                "reorder_level": inv.reorder_level,
            })
    return low_stock


@router.get("/order/{order_id}")
def get_order_detail(order_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if "pharmacist" not in _get_user_roles(current_user) and "admin" not in _get_user_roles(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    order = (
        db.query(Order)
        .options(joinedload(Order.user), joinedload(Order.items).joinedload(OrderItem.product))
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    prescription = db.query(Prescription).filter(Prescription.order_id == order_id).first()
    items = db.query(OrderItem).filter(OrderItem.order_id == order_id).all()
    return {
        "order": {
            "id": order.id,
            "order_number": order.order_number,
            "status": _status_value(order.status),
            "total_amount": float(order.total_amount),
            "customer_name": order.user.full_name if order.user else "Unknown",
            "created_at": order.created_at.isoformat() if order.created_at else None,
        },
        "prescription": {
            "id": prescription.id,
            "verification_status": prescription.verification_status.value,
            "original_filename": prescription.original_filename,
            "rejection_reason": prescription.rejection_reason,
        } if prescription else None,
        "items": [{
            "id": i.id,
            "product_id": i.product_id,
            "product_name": i.product.name if i.product else "Unknown",
            "quantity": i.quantity,
            "unit_price": float(i.unit_price),
        } for i in items],
    }


@router.post("/verify-order")
def verify_order(verification: OrderVerification, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if "pharmacist" not in _get_user_roles(current_user) and "admin" not in _get_user_roles(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    order = db.query(Order).filter(Order.id == verification.order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if verification.action == "APPROVE":
        order.status = OrderStatus.AWAITING_PAYMENT.value
        prescription = db.query(Prescription).filter(Prescription.order_id == verification.order_id).first()
        if prescription:
            prescription.verification_status = VerificationStatus.VERIFIED.value
            prescription.pharmacist_id = current_user.id
        create_audit_log(db, current_user.id, "VERIFY_ORDER", "orders", verification.order_id, None, {"status": OrderStatus.AWAITING_PAYMENT.value})
        db.commit()
        return {"message": "Order approved, awaiting payment"}
    elif verification.action == "REJECT":
        order.status = OrderStatus.REJECTED.value
        prescription = db.query(Prescription).filter(Prescription.order_id == verification.order_id).first()
        if prescription:
            prescription.verification_status = VerificationStatus.REJECTED.value
            prescription.rejection_reason = verification.notes
            prescription.pharmacist_id = current_user.id
        create_audit_log(db, current_user.id, "REJECT_ORDER", "orders", verification.order_id, None, {"status": OrderStatus.REJECTED.value, "reason": verification.notes})
        db.commit()
        return {"message": "Order rejected"}
    elif verification.action == "MODIFY":
        if verification.modified_items:
            for mod_item in verification.modified_items:
                item = db.query(OrderItem).filter(
                    OrderItem.id == mod_item.get("item_id"),
                    OrderItem.order_id == verification.order_id,
                ).first()
                if item:
                    old_values = {"quantity": item.quantity, "notes": item.pharmacist_notes}
                    item.quantity = mod_item.get("quantity", item.quantity)
                    item.pharmacist_notes = mod_item.get("notes", item.pharmacist_notes)
                    create_audit_log(db, current_user.id, "MODIFY_ORDER_ITEM", "order_items", item.id, old_values, {"quantity": item.quantity, "notes": item.pharmacist_notes})
        db.commit()
        return {"message": "Order items modified"}
    return {"message": "Invalid action"}


@router.get("/audit-logs")
def get_audit_logs(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if "pharmacist" not in _get_user_roles(current_user) and "admin" not in _get_user_roles(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    logs = db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(100).all()
    return [{
        "id": l.id,
        "timestamp": l.timestamp.isoformat() if l.timestamp else None,
        "user": {"full_name": l.user.full_name if l.user else "System"},
        "action_taken": l.action_taken,
        "table_affected": l.table_affected,
        "record_id": l.record_id,
        "previous_values": l.previous_values or {},
        "new_values": l.new_values or {},
    } for l in logs]
