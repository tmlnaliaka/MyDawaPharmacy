"""Shared inventory query helpers."""
from sqlalchemy.orm import Session, joinedload

from app.models.models import Inventory


def get_low_stock_rows(db: Session) -> list[dict]:
    """Return serialized low-stock inventory rows using a single SQL-filtered joined query."""
    items = (
        db.query(Inventory)
        .options(joinedload(Inventory.product))
        .filter(
            Inventory.reorder_level > 0,
            (Inventory.quantity_on_hand - Inventory.reserved_quantity) <= Inventory.reorder_level,
        )
        .all()
    )
    return [
        {
            "product_id": inv.product_id,
            "product_name": inv.product.name if inv.product else "Unknown",
            "quantity_on_hand": inv.quantity_on_hand,
            "reserved_quantity": inv.reserved_quantity,
            "available": inv.quantity_on_hand - inv.reserved_quantity,
            "reorder_level": inv.reorder_level,
        }
        for inv in items
    ]
