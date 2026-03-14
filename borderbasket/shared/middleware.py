"""
Middleware stack for the BorderBasket API gateway.

- CorrelationIDMiddleware: assigns/propagates a trace ID on every request
- RequestLoggingMiddleware: structured log of every request/response with timing
- RateLimitMiddleware: simple in-memory rate limiter
"""

import json
import logging
import time
import uuid

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from shared.logging_config import (
    SENSITIVE_FIELDS,
    correlation_id_var,
    redact_dict,
    request_user_id_var,
)

logger = logging.getLogger("api.access")


class CorrelationIDMiddleware(BaseHTTPMiddleware):
    """Assign or forward X-Correlation-ID and store it in a contextvar."""

    async def dispatch(self, request: Request, call_next):
        cid = request.headers.get("X-Correlation-ID", uuid.uuid4().hex)
        request.state.correlation_id = cid
        correlation_id_var.set(cid)
        request_user_id_var.set("-")

        response: Response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        return response


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    Logs every HTTP request with:
    - method, path, query params
    - client IP
    - response status code
    - duration in ms
    - user ID (extracted from JWT sub claim in Authorization header)
    - request body (POST/PUT/PATCH only, sensitive fields redacted)
    """

    SKIP_PATHS = frozenset({"/health", "/docs", "/redoc", "/openapi.json", "/favicon.ico"})
    BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})
    MAX_BODY_LOG = 2048

    async def dispatch(self, request: Request, call_next):
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        start = time.perf_counter()
        client_ip = request.client.host if request.client else "unknown"
        method = request.method
        path = request.url.path
        query = str(request.url.query) if request.url.query else ""

        user_id = self._extract_user_id(request)
        if user_id:
            request_user_id_var.set(user_id)

        body_summary = ""
        if method in self.BODY_METHODS:
            body_summary = await self._safe_read_body(request)

        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            logger.error(
                "%s %s → 500 (unhandled)  %.0fms  ip=%s  user=%s%s%s",
                method, path, duration_ms, client_ip,
                user_id or "-",
                f"  query={query}" if query else "",
                f"  body={body_summary}" if body_summary else "",
            )
            raise

        duration_ms = (time.perf_counter() - start) * 1000
        status = response.status_code

        log_fn = logger.info if status < 400 else (logger.warning if status < 500 else logger.error)
        log_fn(
            "%s %s → %d  %.0fms  ip=%s  user=%s%s%s",
            method, path, status, duration_ms, client_ip,
            user_id or "-",
            f"  query={query}" if query else "",
            f"  body={body_summary}" if body_summary else "",
        )

        return response

    @staticmethod
    def _extract_user_id(request: Request) -> str | None:
        """Best-effort extraction of user ID from a JWT (without verification)."""
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return None
        token = auth[7:]
        try:
            import base64
            parts = token.split(".")
            if len(parts) < 2:
                return None
            padded = parts[1] + "=" * (-len(parts[1]) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded))
            return payload.get("sub")
        except Exception:
            return None

    async def _safe_read_body(self, request: Request) -> str:
        """Read and redact the request body. Returns a short summary string."""
        try:
            raw = await request.body()
            if not raw:
                return ""
            text = raw[:self.MAX_BODY_LOG].decode("utf-8", errors="replace")
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    parsed = redact_dict(parsed)
                return json.dumps(parsed, default=str)[:self.MAX_BODY_LOG]
            except (json.JSONDecodeError, ValueError):
                for field in SENSITIVE_FIELDS:
                    if field in text.lower():
                        return "{redacted form data}"
                return text[:200]
        except Exception:
            return ""


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-memory rate limiter. Replace with Redis-backed in production."""

    def __init__(self, app, calls: int = 100, period: int = 60):
        super().__init__(app)
        self.calls = calls
        self.period = period
        self._buckets: dict[str, list[float]] = {}

    async def dispatch(self, request: Request, call_next):
        key = request.client.host if request.client else "unknown"
        now = time.time()
        hits = self._buckets.setdefault(key, [])
        hits[:] = [t for t in hits if now - t < self.period]
        if len(hits) >= self.calls:
            logger.warning("Rate limit exceeded for %s on %s %s", key, request.method, request.url.path)
            return Response(
                content='{"detail":"Rate limit exceeded"}',
                status_code=429,
                media_type="application/json",
            )
        hits.append(now)
        return await call_next(request)
