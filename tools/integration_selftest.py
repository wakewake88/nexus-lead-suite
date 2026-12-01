r"""Offline adapter self-test using a real local HTTP server.

No provider is contacted and no response is fabricated by the adapter: the
adapters build real HTTP requests against a configurable base URL, and this
local server plays the provider role only for the test.

Usage:
    python tools/integration_selftest.py
"""

from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "shared"))

from nexus_integrations import (  # noqa: E402
    IntegrationNotConfigured,
    integration_status,
    twilio_verify_check,
    twilio_verify_start,
    verify_webhook_signature,
    verify_webhook_token,
    whatsapp_send_template,
    google_places_search,
    google_custom_search,
)

CAPTURED: list[dict] = []


class ProviderStub(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return

    def _respond(self, payload: dict) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        CAPTURED.append(
            {
                "method": self.command,
                "path": self.path,
                "body": body,
                "authorization": self.headers.get("Authorization", ""),
                "idempotency": self.headers.get("X-Idempotency-Key", ""),
            }
        )
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if "textsearch" in self.path:
            self._respond({"status": "OK", "results": [{"name": "شركة اختبار", "place_id": "p1"}]})
        elif "customsearch" in self.path:
            self._respond({"items": [{"title": "نتيجة", "link": "https://example.test/1"}]})
        else:
            self._respond({"status": "unexpected"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path.endswith("/messages"):
            self._respond({"messages": [{"id": "wamid.test.1"}]})
        elif path.endswith("/Verifications"):
            self._respond({"sid": "VE.test", "status": "pending", "channel": "sms"})
        elif path.endswith("/VerificationCheck"):
            self._respond({"status": "approved"})
        else:
            self._respond({"status": "unexpected"})


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), ProviderStub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    keys = [
        "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "META_APP_SECRET",
        "WHATSAPP_WEBHOOK_VERIFY_TOKEN", "GOOGLE_MAPS_API_KEY", "GOOGLE_API_KEY",
        "GOOGLE_CSE_ID", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN",
        "TWILIO_VERIFY_SERVICE_SID", "NEXUS_META_GRAPH_BASE",
        "NEXUS_GOOGLE_MAPS_BASE", "NEXUS_GOOGLE_SEARCH_BASE", "NEXUS_TWILIO_BASE",
    ]
    original = {key: os.environ.get(key) for key in keys}
    failures: list[str] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        print(("  PASS  " if condition else "  FAIL  ") + name + (f" — {detail}" if detail else ""))
        if not condition:
            failures.append(name)

    try:
        # 1) Missing credentials must fail before any network call.
        for key in keys:
            os.environ.pop(key, None)
        CAPTURED.clear()
        try:
            whatsapp_send_template("+966500000000", "approved_template")
            check("missing credentials rejected", False, "adapter returned success")
        except IntegrationNotConfigured:
            check("missing credentials rejected", not CAPTURED, "no outbound request attempted")

        # 2) Meta Cloud API — real POST construction and provider id.
        os.environ.update({
            "WHATSAPP_ACCESS_TOKEN": "test-token",
            "WHATSAPP_PHONE_NUMBER_ID": "12345",
            "NEXUS_META_GRAPH_BASE": base,
        })
        sent = whatsapp_send_template(
            "+966500000000", "approved_template", language_code="ar",
            components=[{"type": "body", "parameters": []}], idempotency_key="idem-1",
        )
        req = CAPTURED[-1]
        payload = json.loads(req["body"])
        check("Meta endpoint", req["path"] == "/v21.0/12345/messages", req["path"])
        check("Meta bearer header", req["authorization"] == "Bearer test-token")
        check("Meta idempotency key", req["idempotency"] == "idem-1")
        check("Meta template payload", payload.get("type") == "template" and payload["template"]["name"] == "approved_template")
        check("Meta message id", sent["provider_message_id"] == "wamid.test.1")

        # 3) Webhook verification.
        os.environ.update({
            "META_APP_SECRET": "app-secret",
            "WHATSAPP_WEBHOOK_VERIFY_TOKEN": "verify-me",
        })
        import hashlib
        import hmac
        raw = b'{"object":"whatsapp_business_account"}'
        sig = "sha256=" + hmac.new(b"app-secret", raw, hashlib.sha256).hexdigest()
        check("webhook HMAC valid", verify_webhook_signature(raw, sig))
        check("webhook HMAC tampered", not verify_webhook_signature(raw, "sha256=bad"))
        check("webhook challenge", verify_webhook_token("subscribe", "verify-me", "12345") == "12345")
        check("webhook wrong token", verify_webhook_token("subscribe", "wrong", "12345") is None)

        # 4) Google adapters.
        os.environ.update({
            "GOOGLE_MAPS_API_KEY": "maps-key",
            "GOOGLE_API_KEY": "search-key",
            "GOOGLE_CSE_ID": "cx-1",
            "NEXUS_GOOGLE_MAPS_BASE": f"{base}/place",
            "NEXUS_GOOGLE_SEARCH_BASE": f"{base}/customsearch/v1",
        })
        places = google_places_search("مقاولات الرياض")
        check("Places results", places and places[0]["place_id"] == "p1")
        check("Places key in query", "maps-key" in CAPTURED[-1]["path"], CAPTURED[-1]["path"])
        results = google_custom_search("أعمال")
        check("CSE results", results and results[0]["url"] == "https://example.test/1")
        check("CSE cx in query", "cx-1" in CAPTURED[-1]["path"], CAPTURED[-1]["path"])

        # 5) Twilio Verify.
        os.environ.update({
            "TWILIO_ACCOUNT_SID": "ACtest",
            "TWILIO_AUTH_TOKEN": "twilio-secret",
            "TWILIO_VERIFY_SERVICE_SID": "VAtest",
            "NEXUS_TWILIO_BASE": f"{base}/v2",
        })
        started = twilio_verify_start("+966500000000")
        check("Twilio start", started["status"] == "pending" and started["sid"] == "VE.test")
        check("Twilio basic auth", CAPTURED[-1]["authorization"].startswith("Basic "))
        check("Twilio check approved", twilio_verify_check("+966500000000", "123456") is True)

        # 6) Status exposes booleans only.
        status = integration_status()
        blob = json.dumps(status)
        for secret in ("test-token", "app-secret", "maps-key", "search-key", "twilio-secret"):
            check(f"status hides {secret[:8]}", secret not in blob)
        check("status delivery_mode", status["delivery_mode"] == "demo", status["delivery_mode"])
    finally:
        server.shutdown()
        server.server_close()
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    if failures:
        print(f"\n{len(failures)} adapter checks failed")
        return 1
    print("\nall integration adapter checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
