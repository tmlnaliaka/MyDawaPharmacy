"""Resilient outbound HTTP client with bounded exponential backoff."""
import asyncio
import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger("pharmforyou.http_client")


async def request_with_retry(
    method: str,
    url: str,
    *,
    timeout: float = 10.0,
    max_attempts: int = 3,
    base_delay: float = 0.25,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    **kwargs: Any,
) -> httpx.Response:
    """Execute an async HTTP request, retrying transient timeouts, connect errors, and 5xx responses.

    Client errors (4xx) are never retried.
    """
    last_exc: Optional[Exception] = None
    client_kwargs: dict[str, Any] = {"timeout": timeout}
    if transport is not None:
        client_kwargs["transport"] = transport

    async with httpx.AsyncClient(**client_kwargs) as client:
        for attempt in range(1, max(1, max_attempts) + 1):
            try:
                response = await client.request(method, url, **kwargs)
                if response.status_code >= 500 and attempt < max_attempts:
                    delay = base_delay * (2 ** (attempt - 1))
                    logger.warning(
                        "Outbound %s %s returned %s (attempt %s/%s); retrying in %.2fs",
                        method,
                        url,
                        response.status_code,
                        attempt,
                        max_attempts,
                        delay,
                    )
                    if delay > 0:
                        await asyncio.sleep(delay)
                    continue
                return response
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_exc = exc
                if attempt < max_attempts:
                    delay = base_delay * (2 ** (attempt - 1))
                    logger.warning(
                        "Outbound %s %s failed (%s, attempt %s/%s); retrying in %.2fs",
                        method,
                        url,
                        type(exc).__name__,
                        attempt,
                        max_attempts,
                        delay,
                    )
                    if delay > 0:
                        await asyncio.sleep(delay)
                    continue
                raise

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"Outbound {method} {url} failed without response")
