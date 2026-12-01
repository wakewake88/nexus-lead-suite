"""Point every screen at the Nginx same-origin gateway and load auth.js.

Running screens against ``http://<host>:8001`` etc. forces cross-origin calls,
makes TLS per-service and leaves the browser without a token hook. This script
rewrites the local API bases to ``location.origin`` and injects the shared
``client-sdk/auth.js`` before the screen scripts.

Usage:
    python tools/unify_frontend_origin.py
"""

from __future__ import annotations

import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"

REPLACEMENTS = [
    ('SCHEME + "://" + HOST + ":8001/ws/v1/security-events"',
     '(SCHEME === "https" ? "wss" : "ws") + "://" + location.host + "/ws/v1/security-events"'),
    ('(SCHEME === "https" ? "wss" : "ws") + "://" + HOST + ":8001/ws/v1/security-events"',
     '(SCHEME === "https" ? "wss" : "ws") + "://" + location.host + "/ws/v1/security-events"'),
    ('(SCHEME === "https" ? "wss" : "ws") + "://" + HOST + ":8003/ws/v1/live-feed"',
     '(SCHEME === "https" ? "wss" : "ws") + "://" + location.host + "/ws/v1/live-feed"'),
    ('proto + "://" + HOST + ":8003/ws/v1/live-feed"',
     'proto + "://" + location.host + "/ws/v1/live-feed"'),
    ('SCHEME + "://" + HOST + ":8001"', 'location.origin'),
    ('SCHEME + "://" + HOST + ":8002"', 'location.origin'),
    ('SCHEME + "://" + HOST + ":8003"', 'location.origin'),
    ('SCHEME + "://" + HOST + ":8004"', 'location.origin'),
    ("const B2B_API = `http://${B2B_HOST}:8002`;",
     "const B2B_API = location.protocol === 'file:' ? `http://${B2B_HOST}:8002` : location.origin;"),
    ("const NEXUS_WS_URL = `ws://${NEXUS_HOST}:8003/ws/v1/live-feed`;",
     "const NEXUS_WS_URL = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/v1/live-feed';"),
    ("const NEXUS_API_BASE = `http://${NEXUS_HOST}:8003`;",
     "const NEXUS_API_BASE = location.protocol === 'file:' ? `http://${NEXUS_HOST}:8003` : location.origin;"),
    ("var BASE = (location.protocol === 'https:' ? 'https://' : 'http://') + HOST + ':8004';",
     "var BASE = location.protocol === 'file:' ? 'http://' + HOST + ':8004' : location.origin;"),
    ('var API = NSCHEME + "://" + NHOST + ":8002";',
     'var API = location.protocol === "file:" ? NSCHEME + "://" + NHOST + ":8002" : location.origin;'),
    ('var PROXY_API = NSCHEME + "://" + NHOST + ":8001";',
     'var PROXY_API = location.protocol === "file:" ? NSCHEME + "://" + NHOST + ":8001" : location.origin;'),
]


def patch_text(text: str) -> tuple[str, int]:
    changes = 0
    for old, new in REPLACEMENTS:
        if old in text:
            changes += text.count(old)
            text = text.replace(old, new)
    return text, changes


def inject_auth(html: str, frontend_relative: str) -> str:
    tag = f'<script src="{frontend_relative}/client-sdk/auth.js"></script>'
    existing = re.compile(r'<script src="[^"]*client-sdk/auth\.js"></script>')
    if existing.search(html):
        return existing.sub(tag, html, count=1)
    match = re.search(r"<head[^>]*>", html, re.IGNORECASE)
    if not match:
        return html
    return html[: match.end()] + "\n  " + tag + html[match.end():]


def main() -> int:
    total_files = 0
    total_changes = 0
    for path in sorted(FRONTEND.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        original = text
        text, changes = patch_text(text)
        relative = os.path.relpath(FRONTEND, path.parent).replace("\\", "/")
        text = inject_auth(text, relative)
        if text != original:
            path.write_text(text, encoding="utf-8", newline="\n")
            total_files += 1
            total_changes += changes
            print(f"{path.relative_to(ROOT)}: {changes} base change(s)")

    for name in ("live-badge.js", "nexus-api.js"):
        path = FRONTEND / "client-sdk" / name
        text = path.read_text(encoding="utf-8")
        original = text
        text, changes = patch_text(text)
        if name == "live-badge.js":
            old = '''      antiBan: SCHEME + "://" + HOST + ":8001",
      scraping: SCHEME + "://" + HOST + ":8002",
      whatsapp: SCHEME + "://" + HOST + ":8003",
      backup: SCHEME + "://" + HOST + ":8004",'''
            new = '''      antiBan: isFile ? SCHEME + "://" + HOST + ":8001" : "",
      scraping: isFile ? SCHEME + "://" + HOST + ":8002" : "",
      whatsapp: isFile ? SCHEME + "://" + HOST + ":8003" : "",
      backup: isFile ? SCHEME + "://" + HOST + ":8004" : "",'''
            if old in text:
                text = text.replace(old, new)
                changes += 1
        if text != original:
            path.write_text(text, encoding="utf-8", newline="\n")
            total_files += 1
            total_changes += changes
            print(f"{path.relative_to(ROOT)}: {changes} base change(s)")

    print(f"files={total_files} replacements={total_changes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
