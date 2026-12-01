"""Shared CORS allow-list and in-process rate limiting.

Canonical copy: ``backend/shared/nexus_guard.py``; copied beside every
``main.py`` like ``nexus_auth.py``. Both controls are environment driven so the
local demo keeps working while a deployment can tighten them:

* ``NEXUS_CORS_ORIGINS`` - comma-separated allow-list. When unset the defaults
  cover the local Nginx gateway (``:8080``) and the local TLS listener
  (``:8443``). Wildcards are deliberately not accepted.
* ``NEXUS_RATE_LIMIT_PER_MIN`` - requests per client IP per path group per
  minute (default 600). ``0`` disables the limiter. Login gets a stricter
  bucket controlled by ``NEXUS_LOGIN_RATE_LIMIT_PER_MIN`` (default 20).

The limiter is per process. With several workers or replicas each process keeps
its own window; Nginx ``limit_req`` is the edge backstop.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from typing import Deque, Dict, List, Tuple

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

_DEFAULT_ORIGINS = (
    "http://127.0.0.1:8080",
    "http://localhost:8080",
    "https://127.0.0.1:8443",
    "https://localhost:8443",
)

_WINDOW_SECONDS = 60.0
_buckets: Dict[Tuple[str, str], Deque[float]] = {}
_lock = threading.Lock()


def cors_origins() -> List[str]:
    raw = os.getenv("NEXUS_CORS_ORIGINS", "").strip()
    if not raw:
        return list(_DEFAULT_ORIGINS)
    allowed: List[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if origin and "*" not in origin:
            allowed.append(origin)
    return allowed or list(_DEFAULT_ORIGINS)


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _client_ip(request: Request) -> str:
    if os.getenv("NEXUS_TRUST_PROXY", "1") != "0":
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        real = request.headers.get("x-real-ip", "")
        if real:
            return real.strip()
    return request.client.host if request.client else "unknown"


def _group(path: str) -> str:
    if path.startswith("/api/v1/auth/login"):
        return "login"
    return "api"


def _prune(bucket: Deque[float], now: float) -> None:
    while bucket and now - bucket[0] >= _WINDOW_SECONDS:
        bucket.popleft()


def install_rate_limit(app: FastAPI) -> None:
    @app.middleware("http")
    async def _rate_limit(request: Request, call_next):
        path = request.url.path
        if request.method == "OPTIONS" or not path.startswith("/api/"):
            return await call_next(request)

        group = _group(path)
        limit = _env_int(
            "NEXUS_LOGIN_RATE_LIMIT_PER_MIN" if group == "login" else "NEXUS_RATE_LIMIT_PER_MIN",
            20 if group == "login" else 600,
        )
        if limit == 0:
            return await call_next(request)

        now = time.monotonic()
        key = (_client_ip(request), group)
        with _lock:
            bucket = _buckets.setdefault(key, deque())
            _prune(bucket, now)
            if len(bucket) >= limit:
                retry = max(1, int(_WINDOW_SECONDS - (now - bucket[0])))
                return JSONResponse(
                    status_code=429,
                    content={"detail": f"Rate limit exceeded for {group}; retry in {retry}s"},
                    headers={
                        "Retry-After": str(retry),
                        "X-RateLimit-Limit": str(limit),
                        "X-RateLimit-Remaining": "0",
                    },
                )
            bucket.append(now)
            remaining = limit - len(bucket)

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
