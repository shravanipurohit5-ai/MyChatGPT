"""HTTP security middleware: body-size cap, rate limiting, headers.

Deliberately dependency-free (no slowapi): limits are enforced in-process
per route class. That is correct for the current single-process
deployment; if the app is ever run with multiple workers/replicas the
counters are per-process (documented in DEPLOYMENT.md).

- Body size: requests with Content-Length above the cap get 413 before
  routing. Chat JSON is capped by schema (10k chars); image uploads are
  additionally size-checked in the endpoint. Default cap 6 MB.
- Rate limits (per minute, sliding window):
    POST /api/login     30 / IP
    POST /api/register  20 / IP
    POST /api/chat*     60 / authenticated user (fallback IP)
  Disable in tests with RATE_LIMIT_ENABLED=false.
- Headers on every response; API responses are never cached.
"""

import os
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


def _rate_limit_enabled() -> bool:
    return os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _max_body_bytes() -> int:
    try:
        mb = float(os.getenv("MAX_REQUEST_BODY_MB", "6"))
    except (TypeError, ValueError):
        mb = 6.0
    return int(mb * 1024 * 1024)


class _SlidingWindow:
    def __init__(self):
        self._hits = defaultdict(deque)

    def allow(self, key, limit, window_seconds=60.0, now=None) -> bool:
        now = time.monotonic() if now is None else now
        bucket = self._hits[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


limiter = _SlidingWindow()


def check_rate_limit(key, limit, window_seconds=60.0, now=None) -> bool:
    """Exposed for unit tests."""
    return limiter.allow(key, limit, window_seconds, now)


def _user_key(request) -> str:
    """Best-effort per-user key from the JWT subject (unverified decode -
    used only to bucket rate limits, never for authentication itself,
    which get_current_user performs with full verification)."""
    auth = request.headers.get("authorization") or ""
    token = ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token:
        token = request.cookies.get("access_token") or ""
    if token:
        try:
            from jose import jwt

            payload = jwt.get_unverified_claims(token)
            sub = payload.get("sub")
            if sub:
                return f"user:{sub}"
        except Exception:
            pass
    return f"ip:{request.client.host if request.client else 'unknown'}"


def _limit_for(request):
    path = request.url.path
    method = request.method
    if method == "POST" and path == "/api/login":
        return 30, f"login:{request.client.host if request.client else 'unknown'}"
    if method == "POST" and path == "/api/register":
        return 20, f"register:{request.client.host if request.client else 'unknown'}"
    if method == "POST" and path.startswith("/api/chat"):
        return 60, f"chat:{_user_key(request)}"
    return None, None


class SecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        # 1. Body-size cap (declared length; chunked bodies without a
        #    length are still bounded by endpoint-level checks/schema).
        length = request.headers.get("content-length")
        if length:
            try:
                if int(length) > _max_body_bytes():
                    return JSONResponse(
                        {"detail": "Request body is too large."}, status_code=413
                    )
            except ValueError:
                pass

        # 2. Rate limiting on sensitive endpoints.
        if _rate_limit_enabled():
            limit, key = _limit_for(request)
            if limit is not None and not limiter.allow(key, limit):
                return JSONResponse(
                    {"detail": "Too many requests. Please slow down and retry shortly."},
                    status_code=429,
                )

        response = await call_next(request)

        # 3. Security headers (cheap, always on).
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
