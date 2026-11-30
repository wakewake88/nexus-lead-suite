"""State persistence for Nexus FastAPI microservices.

Backend selection (at startup):
  * DATABASE_URL reachable  -> PostgreSQL table nexus_service_state (JSONB)
  * otherwise               -> <service_dir>/.state/state.json

The in-memory dictionaries remain the working state; this module mirrors them
so a restart (local process or Docker container) restores real state. Writes
happen after every mutating HTTP request, periodically (background workers)
and on shutdown.

Storage in Docker:
  * DATABASE_URL=postgresql://...@postgres:5432/nexus_lead_suite
  * /app/.state volume is the fallback when Postgres is unavailable.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from enum import Enum
from pathlib import Path
from typing import Any, Callable

try:  # psycopg2 is optional locally, required in Docker (added to requirements)
    import psycopg2
except ImportError:  # pragma: no cover
    psycopg2 = None

logger = logging.getLogger("NexusPersistence")


def _json_default(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if hasattr(value, "model_dump"):  # pydantic v2
        return value.model_dump(mode="json")
    raise TypeError(f"Cannot serialize {type(value).__name__}")


class StatePersister:
    def __init__(self, export_fn: Callable[[], dict], import_fn: Callable[[dict], None],
                 interval: float = 5.0) -> None:
        self.path = Path(os.getenv("STATE_FILE") or Path(__file__).parent / ".state" / "state.json")
        self.export_fn = export_fn
        self.import_fn = import_fn
        self.interval = interval
        self.service = os.getenv("STATE_SERVICE_NAME") or Path(__file__).parent.name
        self.database_url = os.getenv("DATABASE_URL") or ""
        self.backend = "json"
        self._task: asyncio.Task | None = None
        self._db = self._connect()

    def _connect(self):
        if not self.database_url or psycopg2 is None:
            return None
        try:
            conn = psycopg2.connect(self.database_url, connect_timeout=3)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            self.backend = "postgres"
            logger.info("State backend: PostgreSQL (%s)", self.service)
            return conn
        except Exception as exc:  # noqa: BLE001 - fallback must be silent
            logger.warning("Postgres unavailable (%s); using JSON state file", exc)
            return None

    def load(self) -> bool:
        try:
            if self._db is not None:
                with self._db.cursor() as cur:
                    cur.execute(
                        "SELECT payload::text FROM nexus_service_state WHERE service = %s",
                        (self.service,),
                    )
                    row = cur.fetchone()
                if row and row[0]:
                    self.import_fn(json.loads(row[0]))
                    logger.info("State restored from PostgreSQL (%s)", self.service)
                    return True
                # migration: existing JSON file -> Postgres on the next save
                if self.path.is_file():
                    self.import_fn(json.loads(self.path.read_text(encoding="utf-8")))
                    self.save()
                    return True
                return False
            if self.path.is_file():
                self.import_fn(json.loads(self.path.read_text(encoding="utf-8")))
                logger.info("State restored from %s", self.path)
                return True
        except Exception as exc:  # noqa: BLE001 - corrupt state must not block boot
            logger.warning("Could not restore state (%s); using fresh seed", exc)
        return False

    def save(self) -> None:
        payload = json.dumps(self.export_fn(), ensure_ascii=False, default=_json_default)
        try:
            if self._db is not None:
                with self._db.cursor() as cur:
                    cur.execute(
                        """INSERT INTO nexus_service_state (service, payload, updated_at)
                           VALUES (%s, %s::jsonb, now())
                           ON CONFLICT (service) DO UPDATE
                           SET payload = EXCLUDED.payload, updated_at = now()""",
                        (self.service, payload),
                    )
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(self.path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("State save failed (%s)", exc)

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval)
            self.save()

    def install(self, app) -> None:
        @app.on_event("startup")
        async def _start_persister() -> None:
            self._task = asyncio.create_task(self._loop())

        @app.on_event("shutdown")
        async def _stop_persister() -> None:
            if self._task:
                self._task.cancel()
            self.save()

        @app.middleware("http")
        async def _save_after_write(request, call_next):
            response = await call_next(request)
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                self.save()
            return response
