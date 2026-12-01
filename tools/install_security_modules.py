"""Install the shared security modules beside each service and patch main.py.

The Docker images build from their own service directory, so the canonical
modules in ``backend/shared`` are copied into every service. This script also
normalises the CORS block and installs rate limiting plus auth routes. It is
idempotent: running it twice changes nothing.

Usage:
    python tools/install_security_modules.py
"""

from __future__ import annotations

import pathlib
import shutil

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHARED = ROOT / "backend" / "shared"
SERVICES = {
    "anti_ban_gateway": 8001,
    "scraping_queues": 8002,
    "whatsapp_dispatcher": 8003,
    "backup_dr": 8004,
}

OLD_CORS = '''app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)'''

NEW_CORS = '''app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
    expose_headers=["Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining"],
)'''

GUARD_IMPORT = "from nexus_guard import cors_origins, install_rate_limit\n"
AUTH_IMPORT_OLD = "from nexus_auth import install_bearer_auth\n"
AUTH_IMPORT_NEW = "from nexus_auth import install_auth_routes, install_bearer_auth, ws_authorized\n"

WS_GUARDS = {
    "anti_ban_gateway": (
        '@app.websocket("/ws/v1/security-events")\nasync def security_events_ws(websocket: WebSocket):\n',
        "security-events",
    ),
    "whatsapp_dispatcher": (
        '@app.websocket("/ws/v1/live-feed")\nasync def websocket_live_feed(websocket: WebSocket):\n',
        "live-feed",
    ),
}


def patch(service: str, port: int) -> None:
    directory = ROOT / "backend" / "services" / service
    for name in ("nexus_auth.py", "nexus_guard.py", "nexus_integrations.py"):
        shutil.copyfile(SHARED / name, directory / name)

    main = directory / "main.py"
    text = main.read_text(encoding="utf-8")
    original = text

    if OLD_CORS in text:
        text = text.replace(OLD_CORS, NEW_CORS)
    if AUTH_IMPORT_NEW not in text:
        text = text.replace(
            "from nexus_auth import install_auth_routes, install_bearer_auth\n",
            AUTH_IMPORT_NEW,
        )
        text = text.replace(AUTH_IMPORT_OLD, AUTH_IMPORT_NEW)
    if GUARD_IMPORT not in text:
        text = text.replace(AUTH_IMPORT_NEW, AUTH_IMPORT_NEW + GUARD_IMPORT)
    install = f"install_bearer_auth(app, {port})"
    if "install_rate_limit(app)" not in text:
        text = text.replace(
            install,
            "# Edge controls: explicit CORS, per-IP limits, login and WS tickets.\n"
            "install_rate_limit(app)\ninstall_auth_routes(app)\n" + install,
        )
    guard_target = WS_GUARDS.get(service)
    if guard_target:
        ws_signature, scope = guard_target
        marker = f'ws_authorized(websocket, "{scope}")'
        if ws_signature in text and marker not in text:
            guard = (
                f'    if not ws_authorized(websocket, "{scope}"):\n'
                f'        await websocket.close(code=4401, reason="Missing or invalid WebSocket ticket")\n'
                f'        return\n'
            )
            text = text.replace(ws_signature, ws_signature + guard, 1)

    if text != original:
        main.write_text(text, encoding="utf-8", newline="\n")
        print(f"{service}: patched")
    else:
        print(f"{service}: already current")


def main() -> int:
    for service, port in SERVICES.items():
        patch(service, port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
