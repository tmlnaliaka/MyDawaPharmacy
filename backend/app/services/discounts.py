DISCOUNT_CODES = {
    "SAVE10": 0.10,
    "SAVE20": 0.20,
    "PHARMA15": 0.15,
}


def validate_discount_code(code: str) -> float:
    normalized = code.strip().upper()
    if not normalized:
        raise ValueError("Discount code is required")
    if normalized not in DISCOUNT_CODES:
        raise ValueError(f"Invalid discount code: {code}")
    return DISCOUNT_CODES[normalized]
