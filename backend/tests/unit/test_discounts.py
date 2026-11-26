import pytest
import sys, os
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from app.services.discounts import validate_discount_code, DISCOUNT_CODES


VALID_CODES = ["SAVE10", "SAVE20", "PHARMA15"]


@pytest.mark.parametrize("code,expected_rate", [
    ("SAVE10", Decimal("0.10")),
    ("SAVE20", Decimal("0.20")),
    ("PHARMA15", Decimal("0.15")),
])
def test_valid_discount_codes(code, expected_rate):
    rate = Decimal(str(validate_discount_code(code)))
    assert rate == expected_rate


@pytest.mark.parametrize("bad_code", ["BADCODE", "FREE", "X", "12345"])
def test_invalid_discount_code_raises(bad_code):
    with pytest.raises(ValueError, match="Invalid discount code"):
        validate_discount_code(bad_code)


def test_empty_string_discount_raises():
    with pytest.raises((ValueError, Exception)):
        validate_discount_code("")


def test_case_insensitive_discount_code():
    assert Decimal(str(validate_discount_code("save10"))) == Decimal("0.10")
    assert Decimal(str(validate_discount_code("PhArMa15"))) == Decimal("0.15")


def test_whitespace_trimmed():
    assert Decimal(str(validate_discount_code("  SAVE20  "))) == Decimal("0.20")
