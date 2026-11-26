import pytest
from decimal import Decimal
import sys, os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from app.services.tax import calculate_tax


def test_standard_tax_rate():
    tax = calculate_tax(Decimal("100.00"), rate=Decimal("0.08"))
    assert tax == Decimal("8.00")


def test_zero_subtotal_yields_zero_tax():
    tax = calculate_tax(Decimal("0.00"), rate=Decimal("0.08"))
    assert tax == Decimal("0.00")


def test_custom_tax_rate():
    tax = calculate_tax(Decimal("100.00"), rate=Decimal("0.15"))
    assert tax == Decimal("15.00")


def test_tax_rounds_to_two_decimals():
    subtotal = Decimal("33.33")
    tax = calculate_tax(subtotal, rate=Decimal("0.0825"))
    assert tax == Decimal(tax.quantize(Decimal("0.01")))


def test_negative_subtotal_raises():
    with pytest.raises(ValueError):
        calculate_tax(Decimal("-10.00"), rate=Decimal("0.08"))


def test_negative_tax_rate_raises():
    with pytest.raises(ValueError):
        calculate_tax(Decimal("100.00"), rate=Decimal("-0.05"))
