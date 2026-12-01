r"""Self-test the shared auth, RBAC, WebSocket ticket, CORS, and rate limiting.

Runs in-process against the anti-ban FastAPI app with a temporary environment,
so it never needs Docker and never touches the live stack.

Usage:
    .\.venv\Scripts\python.exe tools\security_selftest.py
"""

from __future__ import annotations

import os
import pathlib
import sys

SERVICE = pathlib.Path(__file__).resolve().parents[1] / "backend" / "services" / "anti_ban_gateway"
sys.path.insert(0, str(SERVICE))

os.environ.pop("NEXUS_API_TOKEN", None)
os.environ.pop("NEXUS_JWT_SECRET", None)
os.environ.pop("NEXUS_RATE_LIMIT_PER_MIN", None)
os.environ.pop("NEXUS_LOGIN_RATE_LIMIT_PER_MIN", None)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from nexus_auth import verify_ws_ticket  # noqa: E402
from nexus_guard import cors_origins  # noqa: E402

failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {name}{(' — ' + detail) if detail else ''}")
    if not condition:
        failures.append(name)


with TestClient(main.app) as client:
    print("open mode")
    check("health open", client.get("/health").status_code == 200)
    check("api open", client.get("/api/v1/accounts/").status_code == 200)
    check("login disabled", client.post("/api/v1/auth/login", json={"username": "admin", "password": "x"}).status_code == 503)
    ticket = client.post("/api/v1/auth/ws-ticket", json={"scope": "live-feed"}).json()
    check("ws ticket open marker", ticket.get("open") is True, str(ticket))

    print("static token mode")
    os.environ["NEXUS_API_TOKEN"] = "static-secret"
    check("no token 401", client.get("/api/v1/accounts/").status_code == 401)
    check("wrong token 401", client.get("/api/v1/accounts/", headers={"Authorization": "Bearer nope"}).status_code == 401)
    check("valid token 200", client.get("/api/v1/accounts/", headers={"Authorization": "Bearer static-secret"}).status_code == 200)
    check("health stays open", client.get("/health").status_code == 200)

    print("jwt + rbac mode")
    os.environ.pop("NEXUS_API_TOKEN", None)
    os.environ["NEXUS_JWT_SECRET"] = "jwt-secret-for-tests"
    os.environ["NEXUS_USERS"] = (
        '{"admin":{"password":"adminpw","role":"admin"},'
        '"operator":{"password":"operatorpw","role":"operator"},'
        '"viewer":{"password":"viewerpw","role":"viewer"}}'
    )

    unauth = client.get("/api/v1/accounts/")
    check("missing jwt 401", unauth.status_code == 401, unauth.headers.get("www-authenticate", ""))
    bad = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    check("bad password 401", bad.status_code == 401)

    def login(user: str, password: str) -> str:
        response = client.post("/api/v1/auth/login", json={"username": user, "password": password})
        return response.json().get("access_token", "") if response.status_code == 200 else ""

    admin = login("admin", "adminpw")
    operator = login("operator", "operatorpw")
    viewer = login("viewer", "viewerpw")
    check("admin login", bool(admin))
    check("operator login", bool(operator))
    check("viewer login", bool(viewer))

    check("viewer can read", client.get("/api/v1/accounts/", headers={"Authorization": f"Bearer {viewer}"}).status_code == 200)
    create = client.post("/api/v1/accounts/", headers={"Authorization": f"Bearer {viewer}"}, json={})
    check("viewer cannot create 403", create.status_code == 403, str(create.status_code))
    admin_delete = client.delete("/api/v1/accounts/missing", headers={"Authorization": f"Bearer {admin}"})
    check("admin passes method gate", admin_delete.status_code in (200, 204, 404, 422), str(admin_delete.status_code))
    operator_delete = client.delete("/api/v1/accounts/missing", headers={"Authorization": f"Bearer {operator}"})
    check("operator cannot delete 403", operator_delete.status_code == 403, str(operator_delete.status_code))

    ws = client.post(
        "/api/v1/auth/ws-ticket",
        headers={"Authorization": f"Bearer {viewer}"},
        json={"scope": "security-events"},
    )
    payload = ws.json() if ws.status_code == 200 else {}
    check("ws ticket issued", ws.status_code == 200 and bool(payload.get("ticket")))
    check("ws ticket verifies", verify_ws_ticket(payload.get("ticket", ""), "security-events"))
    check("ws ticket scope bound", not verify_ws_ticket(payload.get("ticket", ""), "live-feed"))

    print("rate limiting")
    os.environ["NEXUS_RATE_LIMIT_PER_MIN"] = "2"
    os.environ["NEXUS_LOGIN_RATE_LIMIT_PER_MIN"] = "1"
    headers = {"Authorization": f"Bearer {admin}"}
    codes = [client.get("/api/v1/accounts/", headers=headers).status_code for _ in range(3)]
    # The earlier requests in JWT mode already filled this bucket; the point is
    # that a 429 appears once the limit is reached.
    check("api returns 429", 429 in codes, str(codes))
    limited = client.get("/api/v1/accounts/", headers=headers)
    check("retry-after header", limited.status_code == 429 and "retry-after" in limited.headers, str(limited.headers.get("retry-after")))

print("cors")
origins = cors_origins()
check("explicit allow-list", "*" not in origins and "http://127.0.0.1:8080" in origins, ",".join(origins))

print()
if failures:
    print(f"FAILED: {len(failures)} — {', '.join(failures)}")
    raise SystemExit(1)
print("all security self-tests passed")
