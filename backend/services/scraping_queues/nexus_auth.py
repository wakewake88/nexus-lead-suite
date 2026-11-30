"""Nexus API bearer-token contract and optional enforcement.

Canonical copy: ``backend/shared/nexus_auth.py``. Each service image builds from
its own directory, so this file is copied beside every ``main.py``; keep the
four copies identical.

Every non-health operation advertises the ``BearerAuth`` HTTP bearer scheme in
the OpenAPI document. Enforcement is opt-in: when ``NEXUS_API_TOKEN`` is unset
(the local/demo default) requests stay open, and when it is set every ``/api/``
request must send ``Authorization: Bearer <token>``. WebSocket upgrades are not
covered by this HTTP guard and still need a separate ticket mechanism.
"""

from __future__ import annotations

import hmac
import os
from typing import Any, Dict

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

BEARER_SCHEME_NAME = "BearerAuth"
_OPEN_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _configured_token() -> str:
    return os.getenv("NEXUS_API_TOKEN", "").strip()


def _public_server_url(port: int) -> str:
    explicit = os.getenv("NEXUS_PUBLIC_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    return f"http://127.0.0.1:{port}"


def install_bearer_auth(app: FastAPI, port: int) -> None:
    """Advertise BearerAuth in OpenAPI and enforce it when a token is configured."""

    token = _configured_token()

    @app.middleware("http")
    async def _bearer_guard(request: Request, call_next):
        # Re-read the environment so a restarted worker picks up a rotated token
        # without changing the contract that is served.
        active = _configured_token()
        if active and request.method != "OPTIONS" and request.url.path.startswith("/api/"):
            header = request.headers.get("authorization", "")
            expected = f"Bearer {active}"
            if not hmac.compare_digest(header, expected):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing or invalid bearer token"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)

    original_openapi = app.openapi

    def _openapi_with_security() -> Dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = original_openapi()
        components = schema.setdefault("components", {})
        schemes = components.setdefault("securitySchemes", {})
        schemes[BEARER_SCHEME_NAME] = {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "opaque",
            "description": "Set NEXUS_API_TOKEN on the service and send it as 'Authorization: Bearer <token>'.",
        }
        for path, item in (schema.get("paths") or {}).items():
            if path == "/health":
                continue
            for method, operation in item.items():
                if method.lower() in _OPEN_METHODS and isinstance(operation, dict):
                    operation["security"] = [{BEARER_SCHEME_NAME: []}]
        if not schema.get("servers"):
            schema["servers"] = [{"url": _public_server_url(port)}]
        app.openapi_schema = schema
        return schema

    app.openapi = _openapi_with_security
