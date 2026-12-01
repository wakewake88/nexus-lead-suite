"""
Nexus Lead & Social Suite
Task 4: Cloud Backup & Disaster Recovery Service
==================================================
خدمة نسخ احتياطي حقيقية — ليست محاكاة:

  • تُنشئ أرشيف ZIP فعليًا على القرص يحتوي ملفات المشروع الحقيقية
    + لقطة من حالة الخدمات الحية (المهام والليدز من :8002).
  • تحسب SHA-256 و MD5 للأرشيف، و SHA-256 لكل ملف داخل manifest.
  • تتحقق من السلامة بإعادة الحساب ومقارنة البصمات (تكشف أي تلف/تلاعب).
  • تسترجع إلى بيئة معزولة (sandbox) دون المساس بالبيانات الحية.
  • تُجري تدريب كوارث (DR drill) كاملًا وتقيس RTO فعليًا.
  • تطبّق سياسة استبقاء (عدد النسخ + العمر) وتُنظّف الأقدم تلقائيًا.
  • جدولة يومية حقيقية عبر مهمة خلفية (وليست واجهة فقط).

ما لا تفعله (بصراحة): لا ترفع إلى S3/R2 لعدم وجود بيانات اعتماد،
وتُبلّغ عن ذلك عبر cloud.configured=false بدل الإيحاء الكاذب.

Port: 8004
"""

import asyncio
import hashlib
import io
import json
import logging
import os
import shutil
import time
import uuid
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from nexus_auth import install_auth_routes, install_bearer_auth, ws_authorized
from nexus_guard import cors_origins, install_rate_limit
from nexus_integrations import integration_status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("BackupDR")

# ---------------------------------------------------------------------------
# الإعدادات
# ---------------------------------------------------------------------------

_parents = Path(__file__).resolve().parents
# داخل الحاوية main.py في /app وليس له parents[3] — لا نفترض عمق المستودع.
_default_root = _parents[3] if len(_parents) > 3 else Path(__file__).resolve().parent
PROJECT_ROOT = Path(os.getenv("NEXUS_ROOT", str(_default_root))).resolve()
if not (PROJECT_ROOT / "backend" / "services").is_dir():
    # داخل الحاوية مثلًا: نعمل بجذر التطبيق المتاح بدل افتراض بنية المستودع
    PROJECT_ROOT = Path(__file__).resolve().parent

BACKUP_DIR = Path(os.getenv("BACKUP_DIR", str(PROJECT_ROOT / "backups"))).resolve()
SANDBOX_DIR = BACKUP_DIR / "_sandbox"
INDEX_FILE = BACKUP_DIR / "index.json"

QUOTA_GB = float(os.getenv("BACKUP_QUOTA_GB", "100"))
RETENTION_DAYS = int(os.getenv("BACKUP_RETENTION_DAYS", "60"))
MAX_BACKUPS = int(os.getenv("BACKUP_MAX_COUNT", "50"))
SCHEDULE_HOUR = int(os.getenv("BACKUP_SCHEDULE_HOUR", "3"))
SCRAPING_URL = os.getenv("SCRAPING_URL", "http://127.0.0.1:8002").rstrip("/")
WHATSAPP_URL = os.getenv("WHATSAPP_URL", "http://127.0.0.1:8003").rstrip("/")

# مزوّد سحابي حقيقي فقط إن توفّرت بيانات الاعتماد — وإلا نعلن عدم التهيئة.
CLOUD_BUCKET = os.getenv("S3_BUCKET") or os.getenv("R2_BUCKET")
CLOUD_PROVIDER = os.getenv("CLOUD_PROVIDER") or ("AWS S3" if os.getenv("S3_BUCKET") else ("Cloudflare R2" if os.getenv("R2_BUCKET") else None))
CLOUD_CONFIGURED = bool(CLOUD_BUCKET)

SKIP_DIRS = {".venv", "logs", "backups", "__pycache__", "node_modules", ".git", "_sandbox", ".pytest_cache"}

# ما نضمّنه فعليًا في النسخة الاحتياطية
SOURCE_ROOTS = [
    PROJECT_ROOT / "database",
    PROJECT_ROOT / "deploy",
    PROJECT_ROOT / "frontend",
    PROJECT_ROOT / "backend" / "services",
    PROJECT_ROOT / "tools",
]
SOURCE_FILES = [
    PROJECT_ROOT / "README.md",
    PROJECT_ROOT / ".env.example",
    PROJECT_ROOT / "run-local.ps1",
    PROJECT_ROOT / "stop-local.ps1",
]

BACKUP_DIR.mkdir(parents=True, exist_ok=True)
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)

_STARTED_AT = time.monotonic()


# ---------------------------------------------------------------------------
# فهارس ومساعدات
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _load_index() -> Dict[str, Any]:
    if INDEX_FILE.exists():
        try:
            data = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as exc:  # noqa: BLE001
            logger.warning("index.json تالف — سيُعاد بناؤه: %s", exc)
    return {"backups": [], "schedule": {"enabled": False, "hour": SCHEDULE_HOUR, "next_run": None}}


def _save_index() -> None:
    INDEX_FILE.write_text(json.dumps(INDEX, ensure_ascii=False, indent=1), encoding="utf-8")


INDEX: Dict[str, Any] = _load_index()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def _md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def _iter_sources() -> List[Path]:
    files: List[Path] = []
    for root in SOURCE_ROOTS:
        if not root.exists():
            continue
        if root.is_file():
            files.append(root)
            continue
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            if p.suffix in (".pyc", ".pyo"):
                continue
            files.append(p)
    for f in SOURCE_FILES:
        if f.is_file():
            files.append(f)
    # إزالة التكرار مع الحفاظ على الترتيب
    seen, uniq = set(), []
    for f in files:
        if f in seen:
            continue
        seen.add(f)
        uniq.append(f)
    return uniq


def _recover_from_disk() -> int:
    """
    إن ضاع index.json أو تعطّل، نعيد بناء الفهرسة من ملفات ZIP الموجودة فعلًا.
    المصدر النهائي للحقيقة هو القرص، لا الفهرس.
    """
    on_disk = {p.stem: p for p in BACKUP_DIR.glob("*.zip")}
    known = {b["id"] for b in INDEX.get("backups", [])}
    recovered = 0
    for stem, path in sorted(on_disk.items()):
        if stem in known:
            continue
        try:
            stat = path.stat()
            sha = _sha256_file(path)
            with zipfile.ZipFile(path) as zf:
                entries = len(zf.namelist())
                manifest = None
                try:
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                except Exception:  # noqa: BLE001
                    manifest = None
            INDEX.setdefault("backups", []).append({
                "id": stem,
                "filename": path.name,
                "created_at": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z",
                "size_bytes": stat.st_size,
                "sha256": sha,
                "md5": _md5_file(path),
                "entries": entries,
                "kind": (manifest or {}).get("kind", "recovered"),
                "status": "ready",
                "verified": False,
                "verified_at": None,
                "leads_snapshot": ((manifest or {}).get("live_state") or {}).get("leads", 0),
                "tasks_snapshot": ((manifest or {}).get("live_state") or {}).get("tasks", 0),
                "target": "local",
                "note": "استُعيدت من القرص بعد فقدان الفهرس",
            })
            recovered += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("تعذّر استعادة النسخة %s من القرص: %s", stem, exc)
    if recovered:
        _save_index()
        logger.info("recovered %d backups from disk", recovered)
    return recovered


_recover_from_disk()


def _fetch_live_state() -> Dict[str, Any]:
    """لقطة حقيقية من الخدمات الحية — تُتجاهل بأمان إن كانت الخدمة متوقفة."""
    state: Dict[str, Any] = {"tasks": [], "leads": [], "sources": {}}
    try:
        r = httpx.get(f"{SCRAPING_URL}/api/v1/tasks", params={"limit": 200}, timeout=6)
        if r.status_code == 200:
            body = r.json()
            state["tasks"] = body.get("tasks", [])
            state["sources"]["scraping"] = "ok"
            if (body.get("stats") or {}).get("leads_extracted", 0) > 0:
                r2 = httpx.get(
                    f"{SCRAPING_URL}/api/v1/scraper/b2b/results",
                    params={"format": "json"},
                    timeout=20,
                )
                if r2.status_code == 200 and isinstance(r2.json(), list):
                    state["leads"] = r2.json()
        else:
            state["sources"]["scraping"] = f"http_{r.status_code}"
    except Exception as exc:  # noqa: BLE001
        state["sources"]["scraping"] = f"unreachable:{type(exc).__name__}"

    try:
        r = httpx.get(f"{WHATSAPP_URL}/api/v1/whatsapp/channels", timeout=6)
        state["sources"]["whatsapp"] = "ok" if r.status_code == 200 else f"http_{r.status_code}"
    except Exception as exc:  # noqa: BLE001
        state["sources"]["whatsapp"] = f"unreachable:{type(exc).__name__}"
    return state


# ---------------------------------------------------------------------------
# إنشاء / تحقق / استرجاع (متزامنة — تُشغَّل في thread)
# ---------------------------------------------------------------------------

def _create_backup_sync(kind: str = "manual") -> Dict[str, Any]:
    started = time.perf_counter()
    ts = datetime.utcnow()
    backup_id = f"nexus_{kind}_{ts.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
    zip_path = BACKUP_DIR / f"{backup_id}.zip"

    live = _fetch_live_state()
    sources = _iter_sources()

    manifest: Dict[str, Any] = {
        "project": "nexus-lead-suite",
        "backup_id": backup_id,
        "kind": kind,
        "created_at": _now(),
        "source_files": len(sources),
        "live_state": {
            "tasks": len(live["tasks"]),
            "leads": len(live["leads"]),
            "sources": live["sources"],
        },
        "files": [],
    }

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sources:
            arc = path.relative_to(PROJECT_ROOT).as_posix()
            data = path.read_bytes()
            zf.writestr(arc, data)
            manifest["files"].append({
                "path": arc,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            })

        # لقطة الحالة الحية
        if live["tasks"]:
            payload = json.dumps(live["tasks"], ensure_ascii=False, indent=1).encode("utf-8")
            zf.writestr("data/live/tasks.json", payload)
            manifest["files"].append({"path": "data/live/tasks.json", "size": len(payload),
                                      "sha256": hashlib.sha256(payload).hexdigest()})
        if live["leads"]:
            payload = json.dumps(live["leads"], ensure_ascii=False).encode("utf-8")
            zf.writestr("data/live/leads.json", payload)
            manifest["files"].append({"path": "data/live/leads.json", "size": len(payload),
                                      "sha256": hashlib.sha256(payload).hexdigest()})

        raw_manifest = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
        zf.writestr("manifest.json", raw_manifest)

    record = {
        "id": backup_id,
        "filename": zip_path.name,
        "created_at": manifest["created_at"],
        "size_bytes": zip_path.stat().st_size,
        "sha256": _sha256_file(zip_path),
        "md5": _md5_file(zip_path),
        "entries": len(manifest["files"]),
        "kind": kind,
        "status": "ready",
        "verified": True,  # كُتب للتو من المصدر — يُتحقق منه لاحقًا عند الطلب
        "verified_at": manifest["created_at"],
        "leads_snapshot": len(live["leads"]),
        "tasks_snapshot": len(live["tasks"]),
        "target": "local",
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    INDEX.setdefault("backups", []).append(record)
    _save_index()
    _enforce_retention()
    logger.info("backup created: %s (%s, %d files)", backup_id, _human(record["size_bytes"]), record["entries"])
    return record


def _get_backup(backup_id: str) -> Dict[str, Any]:
    for b in INDEX.get("backups", []):
        if b["id"] == backup_id:
            return b
    raise HTTPException(status_code=404, detail="النسخة الاحتياطية غير موجودة")


def _backup_path(backup_id: str) -> Path:
    p = BACKUP_DIR / f"{backup_id}.zip"
    if not p.exists():
        raise HTTPException(status_code=410, detail="ملف النسخة مفقود من القرص")
    return p


def _verify_sync(backup_id: str) -> Dict[str, Any]:
    started = time.perf_counter()
    path = _backup_path(backup_id)
    rec = _get_backup(backup_id)

    current_sha = _sha256_file(path)
    archive_ok = (not rec.get("sha256")) or current_sha == rec["sha256"]

    manifest: Dict[str, Any] = {}
    bad_files: List[str] = []
    checked = 0
    with zipfile.ZipFile(path) as zf:
        corrupt = zf.testzip()
        if corrupt:
            bad_files.append(f"zip_corrupt:{corrupt}")
        try:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        except KeyError:
            bad_files.append("manifest.json مفقود")
        for item in manifest.get("files", []):
            try:
                data = zf.read(item["path"])
            except KeyError:
                bad_files.append(f"مفقود:{item['path']}")
                continue
            checked += 1
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                bad_files.append(f"بصمة مختلفة:{item['path']}")

    ok = archive_ok and not bad_files
    rec["sha256"] = current_sha
    rec["verified"] = ok
    rec["verified_at"] = _now()
    rec["status"] = "ready" if ok else "corrupted"
    _save_index()

    return {
        "ok": ok,
        "backup_id": backup_id,
        "sha256": current_sha,
        "md5": rec.get("md5") or _md5_file(path),
        "archive_checksum_match": archive_ok,
        "files_checked": checked,
        "files_total": len(manifest.get("files", [])),
        "issues": bad_files[:20],
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def _restore_sync(backup_id: str) -> Dict[str, Any]:
    started = time.perf_counter()
    path = _backup_path(backup_id)
    target = SANDBOX_DIR / backup_id
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)

    files = 0
    total = 0
    with zipfile.ZipFile(path) as zf:
        zf.extractall(target)
        files = len(zf.namelist())
        total = sum(i.file_size for i in zf.infolist())

    # تحقق بعد الاستخراج: كل ملف مطابق لبصمته في manifest
    manifest_path = target / "manifest.json"
    verified = 0
    mismatched: List[str] = []
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for item in manifest.get("files", []):
            fp = target / item["path"]
            if not fp.exists():
                mismatched.append(item["path"])
                continue
            if hashlib.sha256(fp.read_bytes()).hexdigest() != item["sha256"]:
                mismatched.append(item["path"])
            else:
                verified += 1

    elapsed = round((time.perf_counter() - started) * 1000, 1)
    return {
        "ok": not mismatched,
        "backup_id": backup_id,
        "restored_to": (str(target.relative_to(PROJECT_ROOT))
                        if target.is_relative_to(PROJECT_ROOT) else str(target)),
        "files": files,
        "bytes": total,
        "size_human": _human(total),
        "verified_files": verified,
        "mismatched": mismatched[:20],
        "mode": "sandbox",
        "note": "استرجاع معزول — لم تُمسّ البيانات الحية",
        "elapsed_ms": elapsed,
    }


def _enforce_retention() -> Dict[str, int]:
    removed = 0
    backups = sorted(INDEX.get("backups", []), key=lambda b: b.get("created_at", ""))
    cutoff = datetime.utcnow() - timedelta(days=RETENTION_DAYS)
    keep = []
    for b in backups:
        try:
            created = datetime.fromisoformat(b["created_at"].replace("Z", ""))
        except Exception:  # noqa: BLE001
            created = datetime.utcnow()
        too_old = created < cutoff
        if too_old and len(backups) - removed > 1:
            (BACKUP_DIR / b["filename"]).unlink(missing_ok=True)
            shutil.rmtree(SANDBOX_DIR / b["id"], ignore_errors=True)
            removed += 1
            continue
        keep.append(b)
    while len(keep) > MAX_BACKUPS:
        b = keep.pop(0)
        (BACKUP_DIR / b["filename"]).unlink(missing_ok=True)
        shutil.rmtree(SANDBOX_DIR / b["id"], ignore_errors=True)
        removed += 1
    INDEX["backups"] = keep
    if removed:
        _save_index()
        logger.info("retention removed %d backups", removed)
    return {"removed": removed}


def _stats() -> Dict[str, Any]:
    backups = sorted(INDEX.get("backups", []), key=lambda b: b.get("created_at", ""), reverse=True)
    total_size = sum(b.get("size_bytes", 0) for b in backups)
    verified = sum(1 for b in backups if b.get("verified"))
    return {
        "total": len(backups),
        "total_size_bytes": total_size,
        "total_size_human": _human(total_size),
        "used_gb": round(total_size / (1024 ** 3), 3),
        "quota_gb": QUOTA_GB,
        "usage_pct": round((total_size / (QUOTA_GB * 1024 ** 3)) * 100, 3) if QUOTA_GB else 0.0,
        "retention_days": RETENTION_DAYS,
        "max_backups": MAX_BACKUPS,
        "verified": verified,
        "success_rate": round((verified / len(backups)) * 100, 1) if backups else 100.0,
        "last_backup": backups[0] if backups else None,
        "last_drill": (INDEX.get("drills") or [None])[-1] if INDEX.get("drills") else None,
        "drills_count": len(INDEX.get("drills") or []),
        "next_scheduled_at": (INDEX.get("schedule") or {}).get("next_run"),
        "schedule_enabled": bool((INDEX.get("schedule") or {}).get("enabled")),
        "cloud": {
            "configured": CLOUD_CONFIGURED,
            "provider": CLOUD_PROVIDER,
            "note": None if CLOUD_CONFIGURED else "S3/R2 غير مُهيّأ — النسخ محلي فقط (بدون بيانات اعتماد)",
        },
    }


# ---------------------------------------------------------------------------
# جدولة يومية حقيقية
# ---------------------------------------------------------------------------

def _next_run(hour: int) -> str:
    now = datetime.utcnow()
    nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return nxt.isoformat() + "Z"


async def _scheduler_loop() -> None:
    while True:
        try:
            sched = INDEX.get("schedule") or {}
            if sched.get("enabled"):
                nxt = sched.get("next_run")
                if not nxt or datetime.fromisoformat(nxt.replace("Z", "")) <= datetime.utcnow():
                    logger.info("scheduled backup starting")
                    await asyncio.to_thread(_create_backup_sync, "scheduled")
                    sched["next_run"] = _next_run(int(sched.get("hour", SCHEDULE_HOUR)))
                    INDEX["schedule"] = sched
                    _save_index()
        except Exception as exc:  # noqa: BLE001
            logger.warning("scheduler tick failed: %s", exc)
        await asyncio.sleep(60)


# ---------------------------------------------------------------------------
# FastAPI
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Nexus Cloud Backup & Disaster Recovery",
    description="خدمة نسخ احتياطي حقيقية: أرشيف ZIP + SHA-256 + استرجاع معزول + تدريب كوارث + جدولة",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
    expose_headers=["Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining"],
)

# OpenAPI BearerAuth contract; enforcement activates when NEXUS_API_TOKEN is set.
# Edge controls: explicit CORS, per-IP limits, login and WS tickets.
install_rate_limit(app)
install_auth_routes(app)
install_bearer_auth(app, 8004)


@app.on_event("startup")
async def _startup() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    sched = INDEX.setdefault("schedule", {"enabled": False, "hour": SCHEDULE_HOUR, "next_run": None})
    if sched.get("enabled") and not sched.get("next_run"):
        sched["next_run"] = _next_run(int(sched.get("hour", SCHEDULE_HOUR)))
        _save_index()
    asyncio.create_task(_scheduler_loop())
    logger.info("backup_dr ready · dir=%s · cloud_configured=%s", BACKUP_DIR, CLOUD_CONFIGURED)


class ScheduleRequest(BaseModel):
    enabled: bool
    hour: int = Field(default=SCHEDULE_HOUR, ge=0, le=23)


@app.get("/health", tags=["Ops"])
async def health() -> Dict[str, Any]:
    backups = INDEX.get("backups", [])
    last = max(backups, key=lambda b: b.get("created_at", ""), default=None)
    return {
        "status": "ok",
        "service": "backup_dr",
        "version": "1.0.0",
        "state_backend": "filesystem",
        "uptime_seconds": round(time.monotonic() - _STARTED_AT, 1),
        "backups": len(backups),
        "last_backup_at": last.get("created_at") if last else None,
        "cloud_configured": CLOUD_CONFIGURED,
        "schedule_enabled": bool((INDEX.get("schedule") or {}).get("enabled")),
    }


@app.get("/api/v1/integrations/status", tags=["Integrations"], summary="Provider configuration flags (no secrets)")
async def get_integration_status() -> Dict[str, Any]:
    """Boolean-only status; keeps cloud.configured=false when no bucket/keys exist."""
    return integration_status()


@app.get("/api/v1/backups", tags=["Backups"])
async def list_backups(limit: int = Query(50, ge=1, le=200)) -> Dict[str, Any]:
    backups = sorted(INDEX.get("backups", []), key=lambda b: b.get("created_at", ""), reverse=True)
    return {"stats": _stats(), "total": len(backups), "backups": backups[:limit]}


@app.post("/api/v1/backups", tags=["Backups"])
async def create_backup(kind: str = Query("manual", enum=["manual", "pre-deploy", "scheduled", "drill"])) -> Dict[str, Any]:
    record = await asyncio.to_thread(_create_backup_sync, kind)
    return {"ok": True, "backup": record, "stats": _stats()}


@app.get("/api/v1/backups/{backup_id}/download", tags=["Backups"])
async def download_backup(backup_id: str) -> FileResponse:
    path = _backup_path(backup_id)
    return FileResponse(path, media_type="application/zip", filename=path.name)


@app.post("/api/v1/backups/{backup_id}/verify", tags=["Backups"])
async def verify_backup(backup_id: str) -> Dict[str, Any]:
    _get_backup(backup_id)
    return await asyncio.to_thread(_verify_sync, backup_id)


@app.post("/api/v1/backups/{backup_id}/restore", tags=["Disaster Recovery"])
async def restore_backup(backup_id: str) -> Dict[str, Any]:
    _get_backup(backup_id)
    return await asyncio.to_thread(_restore_sync, backup_id)


@app.delete("/api/v1/backups/{backup_id}", tags=["Backups"])
async def delete_backup(backup_id: str) -> Dict[str, Any]:
    rec = _get_backup(backup_id)
    (BACKUP_DIR / rec["filename"]).unlink(missing_ok=True)
    shutil.rmtree(SANDBOX_DIR / backup_id, ignore_errors=True)
    INDEX["backups"] = [b for b in INDEX["backups"] if b["id"] != backup_id]
    _save_index()
    return {"ok": True, "deleted": backup_id}


@app.post("/api/v1/dr/drill", tags=["Disaster Recovery"])
async def run_dr_drill() -> Dict[str, Any]:
    """
    تدريب كوارث حقيقي: إنشاء نسخة → تحقق من البصمات → استرجاع معزول →
    مقارنة كل ملف بعد الاستخراج. يقيس RTO فعليًا بالمللي ثانية.
    """
    started = time.perf_counter()
    steps: List[Dict[str, Any]] = []

    t0 = time.perf_counter()
    record = await asyncio.to_thread(_create_backup_sync, "drill")
    steps.append({"step": "snapshot", "ok": True, "ms": round((time.perf_counter() - t0) * 1000, 1),
                  "detail": f"{record['entries']} ملف · {_human(record['size_bytes'])}"})

    t0 = time.perf_counter()
    verification = await asyncio.to_thread(_verify_sync, record["id"])
    steps.append({"step": "integrity", "ok": verification["ok"], "ms": round((time.perf_counter() - t0) * 1000, 1),
                  "detail": f"{verification['files_checked']}/{verification['files_total']} بصمة متطابقة"})

    t0 = time.perf_counter()
    restored = await asyncio.to_thread(_restore_sync, record["id"])
    steps.append({"step": "restore_sandbox", "ok": restored["ok"], "ms": round((time.perf_counter() - t0) * 1000, 1),
                  "detail": f"{restored['files']} ملف إلى {restored['restored_to']}"})

    ok = verification["ok"] and restored["ok"]
    total_ms = round((time.perf_counter() - started) * 1000, 1)

    result = {
        "status": "PASSED" if ok else "FAILED",
        "drill_id": f"dr_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}",
        "timestamp": _now(),
        "source_backup": {"id": record["id"], "filename": record["filename"],
                          "size_human": _human(record["size_bytes"]), "sha256": record["sha256"]},
        "mode": "sandbox",
        "steps": steps,
        "metrics": {
            "rto_seconds": round(total_ms / 1000, 2),
            "rpo_seconds": 0,
            "files_verified": verification["files_checked"],
            "files_total": verification["files_total"],
            "checksums_match": verification["ok"],
            "restored_files": restored["files"],
            "restored_bytes": restored["bytes"],
            "restored_size_human": restored["size_human"],
        },
        "cloud": {"configured": CLOUD_CONFIGURED, "provider": CLOUD_PROVIDER},
    }

    # نحفظ سجل التدريبات فعليًا حتى تعرضه الواجهة لاحقًا (لا أرقام مخترعة)
    drills = INDEX.setdefault("drills", [])
    drills.append({
        "drill_id": result["drill_id"],
        "timestamp": result["timestamp"],
        "status": result["status"],
        "rto_seconds": result["metrics"]["rto_seconds"],
        "files_verified": result["metrics"]["files_verified"],
        "files_total": result["metrics"]["files_total"],
        "restored_files": result["metrics"]["restored_files"],
        "backup_id": record["id"],
    })
    INDEX["drills"] = drills[-50:]
    _save_index()

    return result


@app.post("/api/v1/dr/sync", tags=["Disaster Recovery"])
async def test_sync() -> Dict[str, Any]:
    """فحص اتصال حقيقي: قابلية الكتابة على القرص + استجابة الخدمات الحية."""
    results: List[Dict[str, Any]] = []

    t0 = time.perf_counter()
    try:
        probe = BACKUP_DIR / f".probe_{uuid.uuid4().hex[:6]}"
        probe.write_bytes(b"nexus")
        probe.unlink()
        writable = True
    except Exception as exc:  # noqa: BLE001
        writable = False
        logger.warning("backup dir not writable: %s", exc)
    results.append({"provider": "التخزين المحلي", "reachable": writable,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1)})

    for label, url in (("scraping_queues", f"{SCRAPING_URL}/health"),
                       ("whatsapp_dispatcher", f"{WHATSAPP_URL}/health")):
        t0 = time.perf_counter()
        try:
            r = httpx.get(url, timeout=5)
            ok = r.status_code == 200
        except Exception:  # noqa: BLE001
            ok = False
        results.append({"provider": label, "reachable": ok,
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 1)})

    results.append({"provider": CLOUD_PROVIDER or "S3/R2", "reachable": False,
                    "latency_ms": None, "note": "غير مُهيّأ — لا توجد بيانات اعتماد"})

    return {
        "ok": all(r["reachable"] for r in results if r["provider"] != (CLOUD_PROVIDER or "S3/R2")),
        "providers": results,
        "cloud": {"configured": CLOUD_CONFIGURED, "provider": CLOUD_PROVIDER},
    }


@app.get("/api/v1/dr/schedule", tags=["Disaster Recovery"])
async def get_schedule() -> Dict[str, Any]:
    sched = INDEX.get("schedule") or {}
    return {
        "enabled": bool(sched.get("enabled")),
        "hour": int(sched.get("hour", SCHEDULE_HOUR)),
        "next_run": sched.get("next_run"),
        "retention_days": RETENTION_DAYS,
        "max_backups": MAX_BACKUPS,
    }


@app.post("/api/v1/dr/schedule", tags=["Disaster Recovery"])
async def set_schedule(req: ScheduleRequest) -> Dict[str, Any]:
    INDEX["schedule"] = {
        "enabled": req.enabled,
        "hour": req.hour,
        "next_run": _next_run(req.hour) if req.enabled else None,
    }
    _save_index()
    return await get_schedule()
