import pytest
from fastapi import status
from app.core.middleware import sanitize_text


XSS_PAYLOADS = [
    '<script>alert("xss")</script>',
    '<img src=x onerror=alert(1)>',
    '"><script>alert(1)</script>',
    "javascript:alert(1)",
    '<svg onload=alert(1)>',
]


def _strip_xss(value: str) -> str:
    return sanitize_text(value)


@pytest.mark.parametrize("payload", XSS_PAYLOADS)
def test_xss_in_sanitization_blocked(payload):
    sanitized = _strip_xss(payload)
    assert "<script" not in sanitized.lower()
    assert "javascript:" not in sanitized.lower()
    assert "onerror" not in sanitized.lower()
    assert "onload" not in sanitized.lower()


def test_sql_injection_in_login_email(client):
    payload = {"email": "admin' OR '1'='1", "password": "x"}
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_422_UNPROCESSABLE_CONTENT)


def test_oversized_input_rejected(client):
    long_name = "a" * 300
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "big@example.com", "full_name": long_name, "password": "securepass123"},
    )
    assert response.status_code in (status.HTTP_400_BAD_REQUEST, status.HTTP_422_UNPROCESSABLE_CONTENT)


def test_special_chars_in_email_sanitized(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": 'test<script>@example.com', "full_name": "Test", "password": "securepass123"},
    )
    assert response.status_code in (status.HTTP_400_BAD_REQUEST, status.HTTP_422_UNPROCESSABLE_CONTENT)
