"""Real adapters for Meta WhatsApp Cloud, Google, Twilio Verify and cloud backups.

Canonical copy: ``backend/shared/nexus_integrations.py``; copied beside every
``main.py`` by ``tools/install_security_modules.py``.

Rules enforced here:

* Every outbound call uses the real provider HTTPS endpoint. Base URLs can be
  overridden with ``NEXUS_*_BASE`` variables only for offline adapter tests.
* Missing credentials raise ``IntegrationNotConfigured``. Nothing is faked and
  no "sent" result is returned unless the provider returned a message id.
* Secret values are never logged or returned by ``integration_status()``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

DEFAULT_META_BASE = "https://graph.facebook.com"
DEFAULT_GOOGLE_MAPS_BASE = "https://maps.googleapis.com/maps/api/place"
DEFAULT_GOOGLE_SEARCH_BASE = "https://www.googleapis.com/customsearch/v1"
DEFAULT_TWILIO_BASE = "https://verify.twilio.com/v2"


class IntegrationError(RuntimeError):
    """Provider rejected the request or returned an unusable response."""


class IntegrationNotConfigured(IntegrationError):
    """Required credentials are missing; no outbound call was attempted."""


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _require(names: List[str]) -> Dict[str, str]:
    values = {name: _env(name) for name in names}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise IntegrationNotConfigured(
            "_missing credentials: " + ", ".join(missing)
        )
    return values


def _request(
    url: str,
    *,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    payload: Optional[Dict[str, Any]] = None,
    basic_auth: Optional[tuple[str, str]] = None,
    timeout: int = 20,
) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    final_headers = dict(headers or {})
    if data is not None:
        final_headers.setdefault("Content-Type", "application/json")
    if basic_auth is not None:
        raw = f"{basic_auth[0]}:{basic_auth[1]}".encode("utf-8")
        final_headers["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
    request = urllib.request.Request(url, data=data, headers=final_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise IntegrationError(f"provider returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise IntegrationError(f"provider unreachable: {exc.reason}") from exc
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise IntegrationError("provider returned non-JSON response") from exc
    if not isinstance(parsed, dict):
        raise IntegrationError("provider returned an unexpected JSON shape")
    return parsed


# ---------------------------------------------------------------------------
# Meta / WhatsApp Cloud API
# ---------------------------------------------------------------------------
def whatsapp_send_template(
    to: str,
    template_name: str,
    *,
    language_code: str = "ar",
    components: Optional[List[Dict[str, Any]]] = None,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Send an approved WhatsApp template and return the provider message id.

    The template must already be approved by Meta. Free-form messages are not
    supported by the Cloud API and are deliberately not emulated here.
    """
    cfg = _require(["WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"])
    version = _env("META_GRAPH_VERSION") or "v21.0"
    base = _env("NEXUS_META_GRAPH_BASE") or DEFAULT_META_BASE
    url = f"{base.rstrip('/')}/{version}/{cfg['WHATSAPP_PHONE_NUMBER_ID']}/messages"
    headers = {"Authorization": f"Bearer {cfg['WHATSAPP_ACCESS_TOKEN']}"}
    if idempotency_key:
        headers["X-Idempotency-Key"] = idempotency_key
    template: Dict[str, Any] = {"name": template_name, "language": {"code": language_code}}
    if components:
        template["components"] = components
    result = _request(
        url,
        method="POST",
        headers=headers,
        payload={
            "messaging_product": "whatsapp",
            "to": to,
            "type": "template",
            "template": template,
        },
    )
    messages = result.get("messages") or []
    if not messages or not messages[0].get("id"):
        raise IntegrationError("provider response contained no message id")
    return {"provider_message_id": messages[0]["id"], "accepted": True}


def verify_webhook_token(mode: str, token: str, challenge: str) -> Optional[str]:
    """Return the Meta challenge only for an exact verify-token match."""
    expected = _env("WHATSAPP_WEBHOOK_VERIFY_TOKEN")
    if not expected or mode != "subscribe" or not hmac.compare_digest(token, expected):
        return None
    return challenge


def verify_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    """Validate ``X-Hub-Signature-256`` from Meta using the app secret."""
    secret = _env("META_APP_SECRET")
    if not secret or not raw_body or not signature_header:
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


# ---------------------------------------------------------------------------
# Google
# ---------------------------------------------------------------------------
def google_places_search(query: str, language: str = "ar", max_results: int = 5) -> List[Dict[str, Any]]:
    """Text search via Google Places API; requires a real API key."""
    if not query.strip():
        raise IntegrationError("query is empty")
    key = _env("GOOGLE_MAPS_API_KEY") or _env("GOOGLE_API_KEY")
    if not key:
        raise IntegrationNotConfigured("_missing credentials: GOOGLE_MAPS_API_KEY or GOOGLE_API_KEY")
    base = _env("NEXUS_GOOGLE_MAPS_BASE") or DEFAULT_GOOGLE_MAPS_BASE
    params = urllib.parse.urlencode({"query": query, "language": language, "key": key})
    result = _request(f"{base.rstrip('/')}/textsearch/json?{params}")
    status = result.get("status")
    if status not in ("OK", "ZERO_RESULTS"):
        raise IntegrationError(f"Google Places status={status}: {result.get('error_message', '')[:200]}")
    return [
        {
            "name": item.get("name"),
            "address": item.get("formatted_address") or item.get("vicinity"),
            "place_id": item.get("place_id"),
            "rating": item.get("rating"),
            "phone": item.get("formatted_phone_number"),
        }
        for item in (result.get("results") or [])[:max_results]
    ]


def google_custom_search(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """Search via Google Custom Search JSON API; requires key and CX id."""
    if not query.strip():
        raise IntegrationError("query is empty")
    config = _require(["GOOGLE_API_KEY", "GOOGLE_CSE_ID"])
    base = _env("NEXUS_GOOGLE_SEARCH_BASE") or DEFAULT_GOOGLE_SEARCH_BASE
    params = urllib.parse.urlencode(
        {"key": config["GOOGLE_API_KEY"], "cx": config["GOOGLE_CSE_ID"], "q": query, "num": max_results}
    )
    result = _request(f"{base}?{params}")
    if "error" in result:
        raise IntegrationError(f"Google CSE error: {str(result['error'])[:200]}")
    return [
        {"title": item.get("title"), "url": item.get("link"), "snippet": item.get("snippet")}
        for item in (result.get("items") or [])[:max_results]
    ]


# ---------------------------------------------------------------------------
# Twilio Verify
# ---------------------------------------------------------------------------
def twilio_verify_start(to: str, channel: str = "sms") -> Dict[str, Any]:
    """Start real phone verification via Twilio Verify v2."""
    config = _require(["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID"])
    base = _env("NEXUS_TWILIO_BASE") or DEFAULT_TWILIO_BASE
    url = f"{base.rstrip('/')}/Services/{config['TWILIO_VERIFY_SERVICE_SID']}/Verifications"
    payload = urllib.parse.urlencode({"To": to, "Channel": channel}).encode("utf-8")
    request = urllib.request.Request(url, data=payload, method="POST")
    raw = f"{config['TWILIO_ACCOUNT_SID']}:{config['TWILIO_AUTH_TOKEN']}".encode("utf-8")
    request.add_header("Authorization", "Basic " + base64.b64encode(raw).decode("ascii"))
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise IntegrationError(f"Twilio returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise IntegrationError(f"Twilio unreachable: {exc.reason}") from exc
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise IntegrationError("Twilio returned non-JSON response") from exc
    return {
        "sid": parsed.get("sid"),
        "status": parsed.get("status"),
        "channel": parsed.get("channel"),
    }


def twilio_verify_check(to: str, code: str) -> bool:
    """Confirm a real Twilio Verify code; never accepts a local shortcut."""
    config = _require(["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID"])
    base = _env("NEXUS_TWILIO_BASE") or DEFAULT_TWILIO_BASE
    url = f"{base.rstrip('/')}/Services/{config['TWILIO_VERIFY_SERVICE_SID']}/VerificationCheck"
    payload = urllib.parse.urlencode({"To": to, "Code": code}).encode("utf-8")
    request = urllib.request.Request(url, data=payload, method="POST")
    raw = f"{config['TWILIO_ACCOUNT_SID']}:{config['TWILIO_AUTH_TOKEN']}".encode("utf-8")
    request.add_header("Authorization", "Basic " + base64.b64encode(raw).decode("ascii"))
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            parsed = json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise IntegrationError(f"Twilio returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise IntegrationError(f"Twilio unreachable: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise IntegrationError("Twilio returned non-JSON response") from exc
    return str(parsed.get("status")) == "approved"


# ---------------------------------------------------------------------------
# Status (booleans only — never return secret values)
# ---------------------------------------------------------------------------
def integration_status() -> Dict[str, Any]:
    bucket = _env("S3_BUCKET") or _env("R2_BUCKET")
    cloud_ready = bool(
        bucket and _env("AWS_ACCESS_KEY_ID") and _env("AWS_SECRET_ACCESS_KEY")
    )
    provider = _env("CLOUD_PROVIDER") or (
        "AWS S3" if _env("S3_BUCKET") else ("Cloudflare R2" if _env("R2_BUCKET") else None)
    )
    return {
        "meta_cloud_api": {
            "configured": bool(_env("WHATSAPP_ACCESS_TOKEN") and _env("WHATSAPP_PHONE_NUMBER_ID")),
            "graph_version": _env("META_GRAPH_VERSION") or "v21.0",
        },
        "meta_webhook": {
            "configured": bool(_env("WHATSAPP_WEBHOOK_VERIFY_TOKEN") and _env("META_APP_SECRET")),
        },
        "google": {
            "places": bool(_env("GOOGLE_MAPS_API_KEY") or _env("GOOGLE_API_KEY")),
            "custom_search": bool(_env("GOOGLE_API_KEY") and _env("GOOGLE_CSE_ID")),
        },
        "twilio_verify": {
            "configured": bool(
                _env("TWILIO_ACCOUNT_SID")
                and _env("TWILIO_AUTH_TOKEN")
                and _env("TWILIO_VERIFY_SERVICE_SID")
            ),
        },
        "cloud": {"configured": cloud_ready, "provider": provider if cloud_ready else None},
        "delivery_mode": _env("NEXUS_DELIVERY_MODE") or "demo",
        "_note": "Configuration flags only. Secrets are never returned. 'demo' never calls a provider.",
    }
