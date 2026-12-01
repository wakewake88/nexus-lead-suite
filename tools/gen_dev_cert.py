"""Generate a local self-signed TLS certificate for the Nginx gateway.

Uses the OpenSSL binary bundled with Git for Windows (or any ``openssl`` on
PATH). The certificate covers ``localhost`` and ``127.0.0.1`` and is for local
development only; production must use a real CA (Let's Encrypt or equivalent).

Usage:
    python tools/gen_dev_cert.py [--force]
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CERT_DIR = ROOT / "deploy" / "certs"


def find_openssl() -> str | None:
    found = shutil.which("openssl")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\Git\usr\bin\openssl.exe",
        r"C:\Program Files\Git\mingw64\bin\openssl.exe",
        "/usr/bin/openssl",
        "/usr/local/bin/openssl",
    ):
        if pathlib.Path(candidate).exists():
            return candidate
    return None


def main() -> int:
    cert = CERT_DIR / "nexus.crt"
    key = CERT_DIR / "nexus.key"
    force = "--force" in sys.argv
    if cert.exists() and key.exists() and not force:
        print(f"certificate already present: {cert}")
        return 0
    openssl = find_openssl()
    if not openssl:
        print("openssl not found; install Git for Windows or OpenSSL", file=sys.stderr)
        return 2

    CERT_DIR.mkdir(parents=True, exist_ok=True)
    command = [
        openssl, "req", "-x509", "-nodes", "-newkey", "rsa:2048",
        "-keyout", str(key), "-out", str(cert),
        "-days", "825", "-subj", "/CN=localhost",
        "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stderr[-1200:], file=sys.stderr)
        return result.returncode
    print(f"generated {cert} and {key} (self-signed, local only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
