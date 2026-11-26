from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from app.core.config import settings


TWOPLACES = Decimal("0.01")


def calculate_tax(subtotal: Decimal, rate: Decimal | None = None) -> Decimal:
    if rate is None:
        rate = Decimal(str(settings.TAX_RATE))
    subtotal = _coerce_decimal(subtotal)
    rate = _coerce_decimal(rate)
    if subtotal < 0:
        raise ValueError("Subtotal cannot be negative")
    if rate < 0:
        raise ValueError("Tax rate cannot be negative")
    tax = (subtotal * rate).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    return tax


def _coerce_decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Numeric value required")
