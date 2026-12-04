#!/usr/bin/env python3
"""Check a public Nexus URL without printing or sending any secret.

Verifies that the public gateway is healthy, the screens load, and the API is
actually protected. No credentials are required: an unauthenticated request
that returns 401 is the expected, secure result.

Usage:
    python tools/check_public_deployment.py https://<name>.trycloudflare.com
"""

from __future__ import annotations

import argparse
import sys

import httpx

CHECKS = (
    ("health", "/health", 200),
    ("screens", "/screens/", 200),
    ("privacy", "/legal/privacy", 200),
    ("terms", "/legal/terms", 200),
    ("api protected", "/api/v1/integrations/status", 401),
    ("ws tickets protected", "/api/v1/auth/ws-ticket", 401),
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="Public base URL, e.g. https://name.trycloudflare.com")
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    base = args.base.rstrip("/")

    failures = 0
    with httpx.Client(timeout=args.timeout, follow_redirects=True) as client:
        for name, path, expected in CHECKS:
            try:
                response = client.get(base + path)
                ok = response.status_code == expected
                print(f"{'PASS' if ok else 'FAIL'} {name}: HTTP {response.status_code} (expected {expected})")
                failures += 0 if ok else 1
            except Exception as exc:  # noqa: BLE001
                print(f"FAIL {name}: {type(exc).__name__}")
                failures += 1

    print(f"\n{len(CHECKS) - failures} passed · {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
