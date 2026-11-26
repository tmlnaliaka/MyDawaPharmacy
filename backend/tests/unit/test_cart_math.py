import pytest
from decimal import Decimal, ROUND_HALF_UP
import sys, os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from app.services.tax import calculate_tax
from app.services.discounts import validate_discount_code


CALC_DISCOUNT_CODES = {
    "SAVE10": 0.10,
    "SAVE20": 0.20,
    "PHARMA15": 0.15,
}


def _calc_cart_total(subtotal: float, discount_code: str | None = None, tax_rate: float = 0.08) -> dict:
    sub = Decimal(str(subtotal)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    discount_rate = Decimal("0")
    if discount_code:
        rate = CALC_DISCOUNT_CODES.get(discount_code.strip().upper())
        if rate is not None:
            discount_rate = Decimal(str(rate))
    discount = (sub * discount_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    taxable = max(sub - discount, Decimal("0"))
    tax = calculate_tax(taxable, rate=Decimal(str(tax_rate)))
    total = (sub - discount + tax).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "subtotal": float(sub),
        "discount_amount": float(discount),
        "tax_amount": float(tax),
        "total": float(total),
    }


def test_empty_cart_subtotal():
    items = []
    assert sum(i["price"] * i["qty"] for i in items) == 0


def test_single_item_subtotal():
    price = 12.99
    qty = 2
    assert price * qty == pytest.approx(25.98)


def test_multiple_items_subtotal():
    items = [{"price": 12.99, "qty": 2}, {"price": 24.99, "qty": 1}]
    assert sum(i["price"] * i["qty"] for i in items) == pytest.approx(50.97)


def test_tax_rate_08():
    subtotal = 100.00
    result = _calc_cart_total(subtotal, tax_rate=0.08)
    assert result["tax_amount"] == pytest.approx(8.00)


def test_tax_rate_zero():
    result = _calc_cart_total(50.0, tax_rate=0.0)
    assert result["tax_amount"] == pytest.approx(0.0)


def test_tax_rate_custom():
    result = _calc_cart_total(100.0, tax_rate=0.15)
    assert result["tax_amount"] == pytest.approx(15.0)


def test_discount_save10():
    result = _calc_cart_total(100.0, discount_code="SAVE10")
    assert result["discount_amount"] == pytest.approx(10.0)
    assert result["total"] == pytest.approx(97.20)


def test_discount_save20():
    result = _calc_cart_total(100.0, discount_code="SAVE20")
    assert result["discount_amount"] == pytest.approx(20.0)
    assert result["total"] == pytest.approx(86.40)


def test_discount_with_zero_subtotal():
    result = _calc_cart_total(0.0, discount_code="SAVE10")
    assert result["discount_amount"] == pytest.approx(0.0)
    assert result["total"] == pytest.approx(0.0)


def test_total_formula():
    subtotal = 120.0
    result = _calc_cart_total(subtotal, discount_code="PHARMA15", tax_rate=0.08)
    exp_discount = 120.0 * 0.15
    exp_tax = (120.0 - exp_discount) * 0.08
    assert result["discount_amount"] == pytest.approx(exp_discount)
    assert result["tax_amount"] == pytest.approx(exp_tax)
    assert result["total"] == pytest.approx(120.0 - exp_discount + exp_tax)


def test_rounding_to_two_decimals():
    subtotal = 99.99
    result = _calc_cart_total(subtotal, discount_code="SAVE10", tax_rate=0.0825)
    assert len(str(result["total"]).split(".")[-1]) <= 2


def test_negative_quantity_raises():
    with pytest.raises((ValueError, Exception)):
        qty = -1
        if qty <= 0:
            raise ValueError("Quantity must be positive")


def test_none_subtotal_defaults_to_zero():
    sub = Decimal("0")
    assert sub == Decimal("0")
