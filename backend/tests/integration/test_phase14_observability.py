"""Phase 14 reliability and observability regression tests."""
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_ready_endpoint_reports_db_latency_ms(client):
    """GET /ready must report database status and non-negative db_latency_ms."""
    res = client.get("/ready")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ready"
    assert body["database"] == "connected"
    assert isinstance(body.get("db_latency_ms"), (int, float))
    assert body["db_latency_ms"] >= 0


def test_unhandled_exception_returns_structured_json_with_request_id():
    """Uncaught exceptions must return JSON with request_id and no raw traceback."""
    from fastapi.routing import APIRoute

    def _boom():
        raise RuntimeError("SECRET_INTERNAL_STACK_DETAIL")

    route_path = "/_test_phase14_boom"
    if not any(getattr(r, "path", None) == route_path for r in app.routes):
        app.router.routes.insert(
            0,
            APIRoute(route_path, _boom, methods=["GET"], include_in_schema=False),
        )

    with TestClient(app, raise_server_exceptions=False) as raw_client:
        res = raw_client.get(route_path, headers={"X-Request-ID": "trace_phase14_01"})
        assert res.status_code == 500
        body = res.json()
        assert body["detail"] == "Internal server error"
        assert body["request_id"] == "trace_phase14_01"
        assert res.headers.get("X-Request-ID") == "trace_phase14_01"
        assert "SECRET_INTERNAL_STACK_DETAIL" not in res.text


@pytest.mark.asyncio
async def test_request_with_retry_retries_transient_errors_and_not_4xx():
    """request_with_retry retries timeouts and 5xx up to max_attempts, but never retries 4xx."""
    from app.core.http_client import request_with_retry

    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise httpx.ConnectTimeout("simulated timeout")
        if attempts["count"] == 2:
            return httpx.Response(503, json={"error": "upstream busy"})
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    res = await request_with_retry(
        "POST",
        "https://example.test/webhook",
        json={"event": "test"},
        max_attempts=3,
        base_delay=0.0,
        transport=transport,
    )
    assert res.status_code == 200
    assert attempts["count"] == 3

    client_err_attempts = {"count": 0}

    def handler_400(request: httpx.Request) -> httpx.Response:
        client_err_attempts["count"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    res_400 = await request_with_retry(
        "POST",
        "https://example.test/webhook",
        json={"event": "bad"},
        max_attempts=3,
        base_delay=0.0,
        transport=httpx.MockTransport(handler_400),
    )
    assert res_400.status_code == 400
    assert client_err_attempts["count"] == 1


def test_payment_service_uses_logging_not_print():
    """services/payment.py must use structured logging instead of print()."""
    payment_src = Path("app/services/payment.py").read_text(encoding="utf-8")
    assert "print(" not in payment_src
