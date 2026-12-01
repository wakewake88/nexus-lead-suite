"""Nexus authentication, authorization, and WebSocket tickets.

Canonical copy: ``backend/shared/nexus_auth.py``. Each service image builds
from its own directory, so this file is copied beside every ``main.py``; keep
the copies identical.

Modes (evaluated per request from the environment):

* ``open``   - neither ``NEXUS_JWT_SECRET`` nor ``NEXUS_API_TOKEN`` is set.
               Local/demo behaviour stays exactly as before.
* ``static`` - ``NEXUS_API_TOKEN`` is set: every ``/api/`` request must send
               ``Authorization: Bearer <token>`` (service-to-service admin).
* ``jwt``    - ``NEXUS_JWT_SECRET`` is set: requests carry a short-lived HS256
               token issued by ``POST /api/v1/auth/login`` with a role claim.
               ``NEXUS_API_TOKEN`` (if also set) is still accepted as admin.

Role policy is method based: ``viewer`` = read, ``operator`` = read + create /
update, ``admin`` = everything including delete. ``DELETE`` and
``POST /api/v1/dr/schedule`` are always admin-only.

WebSocket upgrades cannot send an Authorization header from a browser, so the
client first calls ``POST /api/v1/auth/ws-ticket`` (HTTP-authenticated) and then
connects with ``?ticket=<short-lived HMAC ticket>``. A bearer token may also be
passed as ``?access_token=`` for service clients.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

BEARER_SCHEME_NAME = "BearerAuth"
_OPEN_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
_HTTP_METHODS = {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"}
# Meta calls the webhook without a bearer token; it verifies HMAC + verify-token itself.
_PUBLIC_PATHS = {"/health", "/api/v1/auth/login", "/api/v1/integrations/whatsapp/webhook"}
_READ = {"GET", "HEAD", "OPTIONS"}
_WRITE = {"POST", "PUT", "PATCH"}
_ADMIN_ONLY_PATHS = {"/api/v1/dr/schedule"}
# Authenticated read-only roles still need to open the live streams.
_ANY_ROLE_PATHS = {"/api/v1/auth/ws-ticket"}


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _static_token() -> str:
    return os.getenv("NEXUS_API_TOKEN", "").strip()


def _jwt_secret() -> str:
    return os.getenv("NEXUS_JWT_SECRET", "").strip()


def auth_mode() -> str:
    if _jwt_secret():
        return "jwt"
    if _static_token():
        return "static"
    return "open"


def _public_server_url(port: int) -> str:
    explicit = os.getenv("NEXUS_PUBLIC_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    return f"http://127.0.0.1:{port}"


# ---------------------------------------------------------------------------
# Token helpers (HS256 with the standard library only)
# ---------------------------------------------------------------------------
def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: Dict[str, Any], secret: str) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    signing = (
        _b64e(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    )
    digest = hmac.new(secret.encode("utf-8"), signing.encode("ascii"), hashlib.sha256).digest()
    return signing + "." + _b64e(digest)


def _verify(token: str, secret: str) -> Optional[Dict[str, Any]]:
    try:
        header, body, signature = token.split(".")
        expected = hmac.new(
            secret.encode("utf-8"), f"{header}.{body}".encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(_b64e(expected), signature):
            return None
        payload = json.loads(_b64d(body))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def issue_access_token(subject: str, role: str, ttl: int = 3600) -> str:
    secret = _jwt_secret()
    if not secret:
        raise RuntimeError("NEXUS_JWT_SECRET is not configured")
    now = int(time.time())
    return _sign(
        {"sub": subject, "role": role, "iat": now, "exp": now + ttl, "iss": "nexus", "typ": "access"},
        secret,
    )


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    secret = _jwt_secret()
    if not secret or not token:
        return None
    payload = _verify(token, secret)
    if not payload or payload.get("typ") != "access":
        return None
    return payload


# ---------------------------------------------------------------------------
# Users and roles
# ---------------------------------------------------------------------------
def _configured_users() -> Dict[str, Dict[str, str]]:
    """Read users from NEXUS_USERS JSON or NEXUS_{ROLE}_PASSWORD vars.

    ``NEXUS_USERS`` accepts ``{"name": "password"}`` or
    ``{"name": {"password": "...", "role": "admin"}}``. The fallback variables
    create ``admin``/``operator``/``viewer`` users.
    """
    raw = os.getenv("NEXUS_USERS", "").strip()
    users: Dict[str, Dict[str, str]] = {}
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {}
        for name, value in (parsed or {}).items():
            if isinstance(value, str):
                users[str(name)] = {"password": value, "role": "viewer"}
            elif isinstance(value, dict) and value.get("password"):
                users[str(name)] = {
                    "password": str(value["password"]),
                    "role": str(value.get("role", "viewer")),
                }
    for role in ("admin", "operator", "viewer"):
        password = os.getenv(f"NEXUS_{role.upper()}_PASSWORD", "")
        if password:
            users.setdefault(role, {"password": password, "role": role})
    return users


def authenticate(username: str, password: str) -> Optional[Dict[str, str]]:
    record = _configured_users().get(username)
    if not record:
        return None
    if hmac.compare_digest(password, record["password"]):
        return {"sub": username, "role": record["role"]}
    return None


def role_allows(role: str, method: str, path: str) -> bool:
    method = method.upper()
    if method not in _HTTP_METHODS:
        return True
    if role == "admin":
        return True
    if method == "DELETE" or path.rstrip("/") in _ADMIN_ONLY_PATHS:
        return False
    if role == "operator":
        return method in _READ or method in _WRITE
    return method in _READ


# ---------------------------------------------------------------------------
# WebSocket tickets
# ---------------------------------------------------------------------------
def issue_ws_ticket(scope: str, subject: str = "anonymous", role: str = "viewer", ttl: int = 60) -> str:
    secret = _jwt_secret() or _static_token()
    if not secret:
        return ""
    now = int(time.time())
    return _sign(
        {
            "sub": subject,
            "role": role,
            "scope": scope,
            "iat": now,
            "exp": now + ttl,
            "typ": "ws",
            "jti": secrets.token_hex(8),
        },
        secret,
    )


def verify_ws_ticket(ticket: str, scope: str) -> bool:
    secret = _jwt_secret() or _static_token()
    if not secret or not ticket:
        return False
    payload = _verify(ticket, secret)
    return bool(payload and payload.get("typ") == "ws" and payload.get("scope") == scope)


def ws_authorized(websocket, scope: str) -> bool:
    """Validate an upgrade before ``accept()``; open mode keeps local use working."""
    mode = auth_mode()
    if mode == "open":
        return True
    ticket = websocket.query_params.get("ticket", "")
    if verify_ws_ticket(ticket, scope):
        return True
    token = websocket.query_params.get("access_token", "")
    if mode == "static":
        active = _static_token()
        return bool(token and active and hmac.compare_digest(token, active))
    return decode_access_token(token) is not None


# ---------------------------------------------------------------------------
# Installation
# ---------------------------------------------------------------------------
class LoginBody(BaseModel):
    username: str
    password: str


class TicketBody(BaseModel):
    scope: str = "live-feed"


def install_auth_routes(app: FastAPI) -> None:
    @app.post("/api/v1/auth/login", tags=["Authentication"], summary="Issue a role access token")
    async def login(body: LoginBody):
        mode = auth_mode()
        if mode == "open":
            return JSONResponse(
                status_code=503,
                content={"detail": "Authentication is disabled; set NEXUS_JWT_SECRET to enable login."},
            )
        if mode == "static":
            return JSONResponse(
                status_code=503,
                content={"detail": "Static token mode is active; use NEXUS_API_TOKEN directly."},
            )
        account = authenticate(body.username, body.password)
        if not account:
            return JSONResponse(status_code=401, content={"detail": "Invalid credentials"})
        ttl = int(os.getenv("NEXUS_ACCESS_TOKEN_TTL", "3600"))
        return {
            "access_token": issue_access_token(account["sub"], account["role"], ttl),
            "token_type": "bearer",
            "role": account["role"],
            "expires_in": ttl,
        }

    @app.post("/api/v1/auth/ws-ticket", tags=["Authentication"], summary="Issue a short-lived WebSocket ticket")
    async def ws_ticket(request: Request, body: TicketBody):
        mode = auth_mode()
        if mode == "open":
            return {"ticket": "", "open": True, "expires_in": 0}
        identity = getattr(request.state, "user", None) or {}
        subject = str(identity.get("sub", "anonymous"))
        role = str(identity.get("role", "viewer"))
        ticket = issue_ws_ticket(body.scope, subject, role)
        if not ticket:
            return JSONResponse(status_code=503, content={"detail": "No ticket secret configured"})
        return {"ticket": ticket, "open": False, "expires_in": 60, "scope": body.scope}


def install_bearer_auth(app: FastAPI, port: int) -> None:
    """Advertise BearerAuth in OpenAPI and enforce it per the active mode."""

    @app.middleware("http")
    async def _bearer_guard(request: Request, call_next):
        mode = auth_mode()
        path = request.url.path
        if request.method == "OPTIONS" or path in _PUBLIC_PATHS or not path.startswith("/api/"):
            return await call_next(request)
        if mode == "open":
            request.state.user = {"sub": "anonymous", "role": "admin", "mode": "open"}
            return await call_next(request)

        header = request.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        active_static = _static_token()
        is_static = bool(token and active_static and hmac.compare_digest(token, active_static))

        if mode == "static":
            if is_static:
                request.state.user = {"sub": "service", "role": "admin", "mode": "static"}
                return await call_next(request)
        else:
            payload = decode_access_token(token)
            if payload is None and is_static:
                payload = {"sub": "service", "role": "admin", "mode": "static"}
            if payload is not None:
                role = str(payload.get("role", "viewer"))
                if path.rstrip("/") in _ANY_ROLE_PATHS or role_allows(role, request.method, path):
                    request.state.user = payload
                    return await call_next(request)
                return JSONResponse(
                    status_code=403,
                    content={"detail": f"Role '{role}' cannot perform {request.method} {path}"},
                )

        return JSONResponse(
            status_code=401,
            content={"detail": "Missing or invalid bearer token"},
            headers={"WWW-Authenticate": "Bearer"},
        )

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
            "description": (
                "Send NEXUS_API_TOKEN as a service admin token, or a role token from "
                "POST /api/v1/auth/login as 'Authorization: Bearer <token>'."
            ),
        }
        for path, item in (schema.get("paths") or {}).items():
            if path in _PUBLIC_PATHS:
                continue
            for method, operation in item.items():
                if method.lower() in _OPEN_METHODS and isinstance(operation, dict):
                    operation["security"] = [{BEARER_SCHEME_NAME: []}]
        if not schema.get("servers"):
            schema["servers"] = [{"url": _public_server_url(port)}]
        app.openapi_schema = schema
        return schema

    app.openapi = _openapi_with_security
