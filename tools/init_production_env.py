#!/usr/bin/env python3
"""Create .env.production from the example and fill locally generated secrets.

Secrets are written to disk and never printed. Existing values are preserved,
so re-running the script is safe and will not break an initialized database.

Usage:
    python tools/init_production_env.py --domain nexus.example.com
    python tools/init_production_env.py --domain nexus.example.com --no-users

Generated when empty:
    NEXUS_API_TOKEN, NEXUS_JWT_SECRET, POSTGRES_PASSWORD,
    WHATSAPP_WEBHOOK_VERIFY_TOKEN, NEXUS_USERS (admin/operator/viewer)

Provider credentials (Meta, Google, Twilio, S3/R2) are deliberately left empty.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=")
DOMAIN_RE = re.compile(r"^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
ROLES = ("admin", "operator", "viewer")


def new_secret(nbytes: int) -> str:
    return secrets.token_urlsafe(nbytes)


def key_of(line: str) -> str | None:
    match = KEY_RE.match(line)
    return match.group(1) if match else None


def get_value(lines: list[str], key: str) -> str | None:
    for line in lines:
        if key_of(line) == key:
            return line.split("=", 1)[1]
    return None


def is_filled(lines: list[str], key: str) -> bool:
    value = get_value(lines, key)
    return value is not None and value.strip().strip("\"'") != ""


def set_value(lines: list[str], key: str, value: str) -> None:
    for index, line in enumerate(lines):
        if key_of(line) == key:
            lines[index] = f"{key}={value}"
            return
    lines.append(f"{key}={value}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fill .env.production with generated secrets.")
    parser.add_argument("--domain", help="Public domain, e.g. nexus.example.com")
    parser.add_argument("--env-file", default=str(ROOT / ".env.production"))
    parser.add_argument("--example", default=str(ROOT / ".env.production.example"))
    parser.add_argument(
        "--credentials-file",
        default=str(ROOT / "deploy" / "initial_credentials.txt"),
        help="Where to write generated login passwords (gitignored).",
    )
    parser.add_argument("--no-users", action="store_true", help="Do not generate NEXUS_USERS.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    env_path = Path(args.env_file)
    example_path = Path(args.example)
    credentials_path = Path(args.credentials_file)

    if not example_path.exists():
        print(f"missing template: {example_path}", file=sys.stderr)
        return 2

    created = not env_path.exists()
    lines = example_path.read_text(encoding="utf-8").splitlines() if created else (
        env_path.read_text(encoding="utf-8").splitlines()
    )

    if args.domain:
        domain = args.domain.strip().lower()
        if not DOMAIN_RE.match(domain):
            print(f"invalid domain: {domain}", file=sys.stderr)
            return 2
        set_value(lines, "NEXUS_DOMAIN", domain)
        set_value(lines, "NEXUS_PUBLIC_URL", f"https://{domain}")
        set_value(lines, "NEXUS_CORS_ORIGINS", f"https://{domain}")

    generated: list[str] = []

    def fill(key: str, nbytes: int) -> None:
        if not is_filled(lines, key):
            set_value(lines, key, new_secret(nbytes))
            generated.append(key)

    fill("NEXUS_API_TOKEN", 48)
    fill("NEXUS_JWT_SECRET", 64)
    fill("POSTGRES_PASSWORD", 24)
    fill("WHATSAPP_WEBHOOK_VERIFY_TOKEN", 24)

    passwords: dict[str, str] = {}
    users_configured = is_filled(lines, "NEXUS_USERS") or any(
        is_filled(lines, f"NEXUS_{role.upper()}_PASSWORD") for role in ROLES
    )
    if not args.no_users and not users_configured:
        passwords = {role: new_secret(18) for role in ROLES}
        users = {role: {"password": passwords[role], "role": role} for role in ROLES}
        set_value(lines, "NEXUS_USERS", json.dumps(users, ensure_ascii=False, separators=(",", ":")))
        generated.append("NEXUS_USERS")
    elif users_configured:
        passwords = {}

    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(env_path, 0o600)
    except OSError:
        pass

    if passwords:
        credentials_path.parent.mkdir(parents=True, exist_ok=True)
        credentials_path.write_text(
            "# بيانات دخول Nexus — احفظها في مدير كلمات المرور ثم احذف هذا الملف.\n"
            "# لا ترفعه إلى Git ولا تلصقه في محادثة.\n"
            + "\n".join(f"{role}={password}" for role, password in passwords.items())
            + "\n",
            encoding="utf-8",
        )
        try:
            os.chmod(credentials_path, 0o600)
        except OSError:
            pass

    print(f"{'created' if created else 'updated'} {env_path}")
    print(f"generated: {', '.join(generated) if generated else 'none (existing values kept)'}")
    if passwords:
        print(f"login credentials: {credentials_path} (delete after saving)")
    elif users_configured:
        print("login credentials: existing NEXUS_USERS / NEXUS_*_PASSWORD kept")
    else:
        print("login credentials: skipped (--no-users)")

    if args.domain:
        print(f"domain: https://{args.domain.strip().lower()}")
    else:
        print("domain: not set — edit NEXUS_DOMAIN / NEXUS_PUBLIC_URL / NEXUS_CORS_ORIGINS")

    print("next: fill Meta/Google/Twilio/S3 keys manually, then run the security checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
