"""Validate an exported REA agent-environment bundle over MCP.

Starts `rea environment-serve --replay-only` for the bundle, performs the MCP
handshake, lists tools, and replays the campaign create / pause / resume calls.
Everything is local and deterministic; the bundle never touches live services.
"""

from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import time
import urllib.request


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def post(url: str, payload: dict, session: str | None = None) -> tuple[dict | None, str | None]:
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        sid = resp.headers.get("Mcp-Session-Id") or session
        raw = resp.read().decode("utf-8", "replace")
    if not raw.strip():
        return None, sid
    data_lines = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]
    if data_lines:
        return json.loads("\n".join(data_lines)), sid
    return json.loads(raw), sid


def wait_port(port: int, deadline: float = 40.0) -> bool:
    end = time.time() + deadline
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.25)
    return False


def main() -> int:
    bundle = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "docs/agent-env/nexus-campaign-replay")
    env_dir = next((bundle / "envs").glob("*/"))
    manifest = env_dir / "manifest.json"
    evidence = env_dir / "evidence.json"
    rea = os.environ.get("REA_CMD") or str(pathlib.Path.home() / "AppData/Roaming/npm/rea.cmd")
    port = free_port()
    proc = subprocess.Popen(
        [rea, "environment-serve", str(manifest), "--evidence", str(evidence),
         "--replay-only", "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        if not wait_port(port):
            print("server did not start")
            return 2
        url = f"http://127.0.0.1:{port}/mcp"
        init, sid = post(url, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "nexus-agentenv-check", "version": "1"},
            },
        })
        if not init or "result" not in init:
            print("initialize failed:", json.dumps(init, ensure_ascii=False)[:500])
            return 2
        post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        listed, _ = post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, sid)
        tool_defs = {t["name"]: t for t in listed["result"]["tools"]}
        tools = list(tool_defs)
        print("protocol:", init["result"].get("protocolVersion"))
        print(f"tools ({len(tools)}):", ", ".join(sorted(tools)))
        if os.environ.get("SHOW_SCHEMAS"):
            for name in sorted(tool_defs):
                print(name, json.dumps(tool_defs[name].get("inputSchema"), ensure_ascii=False))

        calls = [
            ("get_farm_tasks", {}),
            ("post_whatsapp_campaigns_send", {
                "body": {
                    "name": "حملة AgentEnv الثالثة",
                    "recipients": [
                        {"name": "ليان", "phone": "+966500000301"},
                        {"name": "عمر", "phone": "+966500000302"},
                    ],
                    "message_template": "مرحبا {الاسم}، يسعدنا خدمتك في {الشركة}.",
                    "human_jitter_min_sec": 10,
                    "human_jitter_max_sec": 14,
                },
            }),
            ("post_whatsapp_campaigns_pause_by_uuid", {"uuid": "37a1b87c-2d2a-4848-ab4d-9ff0bf2bc174"}),
            ("post_whatsapp_campaigns_resume_by_uuid", {"uuid": "37a1b87c-2d2a-4848-ab4d-9ff0bf2bc174"}),
        ]
        failed = 0
        for index, (name, args) in enumerate(calls, start=3):
            reply, _ = post(url, {
                "jsonrpc": "2.0", "id": index, "method": "tools/call",
                "params": {"name": name, "arguments": args},
            }, sid)
            result = (reply or {}).get("result") or {}
            structured = result.get("structuredContent") or {}
            status = structured.get("status")
            body = structured.get("body")
            if isinstance(body, dict):
                status = status or body.get("status")
            text = "".join(part.get("text", "") for part in result.get("content") or [] if isinstance(part, dict))
            is_error = bool(result.get("isError")) or "error" in (reply or {})
            if is_error:
                failed += 1
            print(f"- {name}: error={is_error} status={status!r} text={text[:140]!r}")
        return 1 if failed else 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
