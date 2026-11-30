"""Phase 12 security hardening regression tests."""
from fastapi.middleware.cors import CORSMiddleware

from app.main import app
from app.core.middleware import sanitize_text


def test_cors_disallows_wildcard_methods_and_headers():
    """CORS with allow_credentials=True must use explicit allowlists, not wildcards."""
    cors_mw = [m for m in app.user_middleware if m.cls is CORSMiddleware]
    assert cors_mw, "CORSMiddleware must be registered"
    kwargs = cors_mw[0].kwargs
    assert "*" not in kwargs.get("allow_methods", []), "allow_methods must not contain '*'"
    assert "*" not in kwargs.get("allow_headers", []), "allow_headers must not contain '*'"
    assert "GET" in kwargs.get("allow_methods", [])
    assert "POST" in kwargs.get("allow_methods", [])
    assert "Authorization" in kwargs.get("allow_headers", [])
    assert "Content-Type" in kwargs.get("allow_headers", [])


def test_request_id_validation_rejects_oversized_and_unsafe_values(client):
    """Valid X-Request-ID is preserved; oversized or unsafe values are replaced with a UUID."""
    valid_res = client.get("/health", headers={"X-Request-ID": "req_abc-123"})
    assert valid_res.status_code == 200
    assert valid_res.headers.get("X-Request-ID") == "req_abc-123"

    oversized = "a" * 80
    over_res = client.get("/health", headers={"X-Request-ID": oversized})
    assert over_res.status_code == 200
    rid = over_res.headers.get("X-Request-ID", "")
    assert rid != oversized
    assert len(rid) == 32 and rid.isalnum()

    unsafe = "<script>alert(1)</script>"
    unsafe_res = client.get("/health", headers={"X-Request-ID": unsafe})
    assert unsafe_res.status_code == 200
    rid2 = unsafe_res.headers.get("X-Request-ID", "")
    assert rid2 != unsafe
    assert "<" not in rid2 and len(rid2) == 32


def test_payment_500_does_not_leak_internal_exception_details(client, auth_headers, monkeypatch):
    """Unhandled exceptions in payment endpoints must never leak internal error strings to clients."""
    from app.services.card_payment import CardPaymentService

    def _boom(*args, **kwargs):
        raise RuntimeError("DB_PASSWORD=supersecret_leak_123")

    monkeypatch.setattr(CardPaymentService, "get_user_saved_cards", _boom)

    res = client.get("/api/v1/payments/card/saved", headers=auth_headers)
    assert res.status_code == 500
    assert "supersecret_leak_123" not in res.text
    assert "DB_PASSWORD" not in res.text


def test_input_sanitization_covers_extended_fields(client):
    """InputSanitizationMiddleware strips HTML/script tags from extended user-input fields."""
    from app.core.middleware import SANITIZABLE_FIELDS

    for field in ("full_name", "message", "subject", "shipping_address", "symptoms"):
        assert field in SANITIZABLE_FIELDS, f"{field} must be in SANITIZABLE_FIELDS"

    cleaned = sanitize_text("<script>alert(1)</script>Jane Doe")
    assert "<script>" not in cleaned
    assert "Jane Doe" in cleaned
