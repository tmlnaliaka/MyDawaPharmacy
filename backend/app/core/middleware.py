from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
import bleach
import json


import re

ALLOWED_TAGS: list[str] = []
ALLOWED_ATTRIBUTES: dict[str, list[str]] = {}


def sanitize_text(value: str) -> str:
    if value is None:
        return ""
    cleaned = bleach.clean(
        value,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        strip=True,
    )
    cleaned = re.sub(r"(?i)javascript:", "", cleaned)
    return cleaned


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
        return response


SANITIZABLE_FIELDS = {"name", "notes", "description", "search"}


class InputSanitizationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        content_type = request.headers.get("content-type", "")
        if request.method in ("POST", "PUT", "PATCH") and "application/json" in content_type:
            try:
                body = await request.json()
            except json.JSONDecodeError:
                body = None
            if isinstance(body, dict):
                for key, value in body.items():
                    if key in SANITIZABLE_FIELDS and isinstance(value, str):
                        body[key] = sanitize_text(value)
                request._body = json.dumps(body).encode()
                if hasattr(request, "_json"):
                    request._json = None
        response = await call_next(request)
        return response
