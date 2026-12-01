"""Local same-origin gateway for the no-Docker workflow.

Serves ``frontend/`` and proxies ``/api/*`` and ``/ws/*`` to the four local
uvicorn services, so screens opened at ``http://127.0.0.1:8080`` use the same
relative paths they use behind Nginx. Docker users get the real Nginx gateway
and do not need this module.

Usage (normally started by ``run-local.ps1``):
    python -m uvicorn local_gateway:app --app-dir tools --host 127.0.0.1 --port 8080
"""

from __future__ import annotations

import asyncio
import pathlib
from typing import Dict

import httpx
import websockets
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

ROOT = pathlib.Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"

PREFIX_PORTS: Dict[str, int] = {
    "security": 8001,
    "accounts": 8001,
    "auth": 8001,
    "scraper": 8002,
    "tasks": 8002,
    "whatsapp": 8003,
    "farm": 8003,
    "backups": 8004,
    "dr": 8004,
}

_HOP_HEADERS = {
    "content-encoding",
    "transfer-encoding",
    "connection",
    "content-length",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "upgrade",
}

app = FastAPI(title="Nexus local gateway", docs_url=None, redoc_url=None)


def upstream_port(path: str) -> int:
    parts = [part for part in path.split("/") if part]
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "v1":
        return PREFIX_PORTS.get(parts[2], 8001)
    return 8001


@app.get("/health")
async def health():
    return {"status": "ok", "service": "nexus_local_gateway"}


@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)
async def proxy_api(request: Request, path: str):
    port = upstream_port("/api/" + path)
    url = f"http://127.0.0.1:{port}/api/{path}"
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in _HOP_HEADERS and key.lower() != "host"
    }
    if request.client:
        headers.setdefault("x-real-ip", request.client.host)
    body = await request.body()
    timeout = httpx.Timeout(300.0, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        upstream = await client.request(
            request.method,
            url,
            params=request.query_params,
            content=body,
            headers=headers,
        )
    passthrough = {
        key: value
        for key, value in upstream.headers.items()
        if key.lower() not in _HOP_HEADERS and key.lower() != "content-type"
    }
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=passthrough,
        media_type=upstream.headers.get("content-type"),
    )


@app.websocket("/ws/{path:path}")
async def proxy_ws(websocket: WebSocket, path: str):
    port = 8001 if path.startswith("v1/security-events") else 8003
    query = websocket.url.query
    target = f"ws://127.0.0.1:{port}/ws/{path}"
    if query:
        target += f"?{query}"
    await websocket.accept()
    try:
        async with websockets.connect(target, max_size=None) as upstream:

            async def client_to_upstream():
                while True:
                    message = await websocket.receive()
                    if message.get("type") == "websocket.disconnect":
                        return
                    if message.get("text") is not None:
                        await upstream.send(message["text"])
                    elif message.get("bytes") is not None:
                        await upstream.send(message["bytes"])

            async def upstream_to_client():
                async for message in upstream:
                    if isinstance(message, bytes):
                        await websocket.send_bytes(message)
                    else:
                        await websocket.send_text(message)

            tasks = [
                asyncio.create_task(client_to_upstream()),
                asyncio.create_task(upstream_to_client()),
            ]
            _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
    except Exception:
        pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")
