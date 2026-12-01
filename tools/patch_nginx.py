"""Harden the Nginx gateway: auth route, tasks prefix, security WS, limits, TLS.

Idempotent. The TLS listener expects ``deploy/certs/nexus.crt`` and
``deploy/certs/nexus.key``; ``tools/gen_dev_cert.py`` creates them for local use.

Usage:
    python tools/patch_nginx.py
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONF = ROOT / "deploy" / "nginx.conf"

LIMIT_ZONES = '''    # Rate limiting shared memory zones (edge backstop; services also limit per IP)
    limit_req_zone $binary_remote_addr zone=nexus_api:10m rate=30r/s;
    limit_req_zone $binary_remote_addr zone=nexus_login:10m rate=10r/m;

'''

HSTS_MAP = '''    # HSTS only on TLS connections
    map $scheme $hsts_value {
        https   "max-age=31536000; includeSubDomains";
        default "";
    }

'''

TLS_LISTEN = '''        listen 443 ssl;
        listen [::]:443 ssl;
        ssl_certificate /etc/nginx/certs/nexus.crt;
        ssl_certificate_key /etc/nginx/certs/nexus.key;
        ssl_protocols TLSv1.2 TLSv1.3;
        ssl_ciphers HIGH:!aNULL:!MD5;
        ssl_session_cache shared:NexusTLS:10m;
        ssl_session_timeout 1d;
'''

AUTH_LOCATION = '''        # ----------------------------------------------------------------------
        # 5. المصادقة: تسجيل الدخول وإصدار تذاكر WebSocket
        # ----------------------------------------------------------------------
        location /api/v1/auth/ {
            limit_req zone=nexus_login burst=20 nodelay;
            limit_req_status 429;
            proxy_pass http://upstream_task1_proxy;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
        }

'''

INTEGRATIONS_LOCATION = '''        # ----------------------------------------------------------------------
        # 4b. حالة التكاملات + webhook الواتساب عبر نفس البوابة
        # ----------------------------------------------------------------------
        location /api/v1/integrations/ {
            limit_req zone=nexus_api burst=60 nodelay;
            limit_req_status 429;
            proxy_pass http://upstream_task3_whatsapp_farm;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
        }

'''

SECURITY_WS = '''        # تدفق أحداث الأمان من Task 1 عبر نفس أصل الصفحة
        location = /ws/v1/security-events {
            proxy_pass http://upstream_task1_proxy;
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection $connection_upgrade;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_buffering off;
            proxy_read_timeout 86400s;
            proxy_send_timeout 86400s;
        }

'''


def main() -> int:
    text = CONF.read_text(encoding="utf-8")
    original = text

    if "zone=nexus_api" not in text:
        anchor = "    # خريطة دعم ترقية اتصالات WebSockets اللحظية"
        text = text.replace(anchor, LIMIT_ZONES + anchor, 1)
    if "$hsts_value" not in text:
        anchor = "    # خريطة دعم ترقية اتصالات WebSockets اللحظية"
        text = text.replace(anchor, HSTS_MAP + anchor, 1)
    if "listen 443 ssl;" not in text:
        anchor = "        server_name localhost _;\n"
        text = text.replace(anchor, anchor + TLS_LISTEN, 1)
    if "Strict-Transport-Security" not in text:
        anchor = '        add_header Referrer-Policy "strict-origin-when-cross-origin" always;\n'
        text = text.replace(
            anchor,
            anchor + '        add_header Strict-Transport-Security $hsts_value always;\n',
            1,
        )
    if "location /api/v1/tasks/ {" in text:
        text = text.replace("location /api/v1/tasks/ {", "location /api/v1/tasks {", 1)
    if "location /api/v1/auth/ {" not in text:
        anchor = "        # ----------------------------------------------------------------------\n        # 5. دفق الـ WebSocket"
        text = text.replace(anchor, AUTH_LOCATION + anchor, 1)
    if "location /api/v1/integrations/ {" not in text:
        anchor = "        # ----------------------------------------------------------------------\n        # 5. المصادقة: تسجيل الدخول وإصدار تذاكر WebSocket"
        text = text.replace(anchor, INTEGRATIONS_LOCATION + anchor, 1)
    if "location = /ws/v1/security-events" not in text:
        anchor = "        location /ws/ {"
        text = text.replace(anchor, SECURITY_WS + anchor, 1)

    # Add the edge rate limit to every proxied API location (once).
    if "limit_req zone=nexus_api burst=60" not in text:
        lines = []
        for line in text.splitlines():
            lines.append(line)
            stripped = line.strip()
            if (
                stripped.startswith("location /api/")
                and stripped.endswith("{")
                and not stripped.startswith("location /api/v1/auth/")
            ):
                lines.append("            limit_req zone=nexus_api burst=60 nodelay;")
                lines.append("            limit_req_status 429;")
        text = "\n".join(lines) + ("\n" if text.endswith("\n") else "")

    if text != original:
        CONF.write_text(text, encoding="utf-8", newline="\n")
        print("nginx.conf patched")
    else:
        print("nginx.conf already current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
