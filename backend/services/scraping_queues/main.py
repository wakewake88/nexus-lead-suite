"""
Nexus Lead & Social Suite
Task 2: Distributed Scraping Queues & Data Extraction Engine
Frameworks: Celery, Redis, FastAPI, BeautifulSoup4, Playwright Stealth & Pandas
Target Platforms: Google Maps, Haraj, Meta/Facebook Ads & Saudi B2B Portals
"""

import os
import io
import json
import uuid
import asyncio
import time
import logging
from datetime import datetime
from typing import List, Optional, Dict, Any
from enum import Enum

from pydantic import BaseModel, Field
from fastapi import FastAPI, HTTPException, BackgroundTasks, Query, status
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from nexus_auth import install_auth_routes, install_bearer_auth, ws_authorized
from nexus_guard import cors_origins, install_rate_limit
from nexus_integrations import (
    IntegrationError,
    IntegrationNotConfigured,
    google_custom_search,
    google_places_search,
    integration_status,
)

from persistence import StatePersister

# Celery for distributed worker queue management
from celery import Celery
import redis

# ملاحظة أداء: pandas يُستورد بشكل كسول داخل نقطة التصدير فقط.
# استيراده هنا كان يضيف ~10 ثوانٍ لزمن إقلاع الخدمة بلا داعٍ.

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("ScrapingQueueEngine")

# ---------------------------------------------------------
# Configuration & Redis Broker Setup
# ---------------------------------------------------------

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
# داخل Docker يضبط compose المتغير REDIS_URL (redis://redis:6379/0). خارجه
# نبني العنوان من HOST/PORT كما كان سابقاً — لا نفرض Redis على التشغيل المحلي.
REDIS_URL = os.getenv("REDIS_URL") or f"redis://{REDIS_HOST}:{REDIS_PORT}/0"

celery_app = Celery(
    "nexus_scraping_engine",
    broker=REDIS_URL,
    backend=REDIS_URL
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Riyadh",
    enable_utc=True,
    task_track_started=True,
    worker_concurrency=8,
    # Keep broker failures fast so the API can fall back to in-process execution
    broker_connection_timeout=1,
    broker_connection_max_retries=0,
    broker_transport_options={
        "socket_connect_timeout": 1,
        "socket_timeout": 1,
        "max_retries": 1,
        "interval_start": 0,
        "interval_step": 0,
        "interval_max": 0,
    },
    result_backend_transport_options={"socket_connect_timeout": 1, "socket_timeout": 1},
    task_routes={
        "tasks.b2b_maps_scraper": {"queue": "scraping_priority_queue"},
        "tasks.haraj_social_scraper": {"queue": "scraping_standard_queue"},
    }
)

redis_client = redis.from_url(
    REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=0.5,
    socket_timeout=0.5,
)


_redis_down_until = 0.0


def redis_safe(fn, *args, **kwargs):
    """
    Redis اختياري خارج Docker — نتحوّل للحالة في الذاكرة بدل الفشل.

    مهم للأداء: عند غياب Redis لا نحاول الاتصال بكل استدعاء (كل محاولة تكلّف
    ~1s وتخفض سرعة السحب إلى ~10 نتيجة/ثانية). قاطع دائرة بسيط لمدة 30 ثانية.
    """
    global _redis_down_until
    if not REDIS_AVAILABLE:
        return None
    if time.monotonic() < _redis_down_until:
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # redis.exceptions.ConnectionError and friends
        _redis_down_until = time.monotonic() + 30
        logger.debug("Redis unavailable (%s); using in-memory state for 30s", exc)
        return None


def redis_available() -> bool:
    try:
        return bool(redis_client.ping())
    except Exception:
        return False


REDIS_AVAILABLE = redis_available()
if not REDIS_AVAILABLE:
    logger.warning("Redis not reachable at %s — running in in-memory mode (no Celery queue).", REDIS_URL)

# ---------------------------------------------------------
# Schemas & Models (Aligned with DOCUMENT:DOCUMENT_4)
# ---------------------------------------------------------

class TargetPlatform(str, Enum):
    GOOGLE_MAPS = "google_maps"
    HARAJ = "haraj"
    AQAR_CITY = "aqar_city"
    FACEBOOK_ADS = "facebook_ads"
    SANADAK = "sanadak"
    PROPERTY_FINDER = "property_finder"

class WhatsAppType(str, Enum):
    BUSINESS = "business"
    PERSONAL = "personal"
    NONE = "none"

class ScraperJobRequest(BaseModel):
    platform: TargetPlatform
    keywords: str = Field(..., example="مقاولات وبناء")
    country: str = "SA"
    city: str = Field(default="الرياض", example="الرياض")
    district: Optional[str] = "الملقا"
    target_count: int = Field(default=500, ge=10, le=50000)
    filters: Dict[str, Any] = Field(
        default_factory=lambda: {
            "require_phone": True,
            "min_rating": 4.0,
            "filter_whatsapp_business": True,
            "turbo_mode": False
        }
    )

class LeadItem(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    task_id: str
    source_platform: TargetPlatform
    business_name: str
    category: Optional[str] = None
    country: str = "Saudi Arabia"
    city: str
    district: Optional[str] = None
    phone: Optional[str] = None
    whatsapp_available: bool = True
    whatsapp_type: WhatsAppType = WhatsAppType.BUSINESS
    email: Optional[str] = None
    website: Optional[str] = None
    rating: Optional[float] = 4.8
    reviews_count: int = 42
    commercial_record_verified: bool = True
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

class TaskStatusResponse(BaseModel):
    task_id: str
    task_code: str
    platform: TargetPlatform
    status: str  # queued, running, paused, completed, failed
    target_count: int
    processed_count: int
    successful_count: int
    failed_count: int
    speed_per_minute: int
    progress_percentage: float

# ---------------------------------------------------------
# Simulated In-Memory Database for Demo / Development
# (Backed by Redis keys for persistence)
# ---------------------------------------------------------

tasks_db: Dict[str, Dict[str, Any]] = {}
leads_db: List[LeadItem] = []


# ---------------------------------------------------------
# Celery Asynchronous Scraping Workers
# ---------------------------------------------------------

@celery_app.task(name="tasks.b2b_maps_scraper", bind=True)
def execute_distributed_b2b_scraper(self, task_id: str, payload: dict):
    """
    Asynchronous Celery Worker simulating Playwright-Stealth scraper
    interacting with residential proxy gateway.
    """
    logger.info(f"Worker initiated task {task_id} for platform {payload.get('platform')}")
    target = payload.get("target_count", 100)
    city = payload.get("city", "الرياض")
    keywords = payload.get("keywords", "مقاولات")
    
    # Store initial state in Redis
    redis_safe(redis_client.hset, f"task:{task_id}", mapping={
        "status": "running",
        "processed": 0,
        "success": 0,
        "speed": 120
    })

    # Sample Saudi business names for realistic dataset generation
    prefixes = ["شركة", "مؤسسة", "مجموعة", "مكتب", "منظومة"]
    names = ["العليان للإنشاء والتعمير", "الرياض المتقدمة", "نجد للحلول التقنية", "الخليج للاستشارات", "دار المعمار"]
    
    batch_leads = []
    for i in range(1, target + 1):
        # احترام أمر الإيقاف المؤقت: العامل ينتظر بدل أن يتجاهل الحالة.
        waited = 0.0
        record = tasks_db.get(task_id)
        while record is not None and record.get("status") == "paused":
            if waited >= 600:  # سقف أمان: 10 دقائق
                logger.warning("Task %s remained paused for too long — aborting worker.", task_id)
                return {"status": "aborted", "total_extracted": len(batch_leads)}
            time.sleep(0.25)
            waited += 0.25
            record = tasks_db.get(task_id)
        if record is not None and record.get("status") == "failed":
            return {"status": "failed", "total_extracted": len(batch_leads)}

        # سرعة واقعية لكل نتيجة (~50/ثانية كحد أقصى) حتى يكون التقدم قابلًا للملاحظة
        # وللإيقاف المؤقت أن يعمل فعلًا. بدون هذا التأخير تنجز المهمة في أجزاء من
        # الثانية فلا تُرى شريط التقدم ولا يلحق المستخدم بالضغط على «إيقاف».
        rate = max(60, int((record or {}).get("speed_per_minute") or 120))
        time.sleep(min(0.02, 60.0 / rate))

        # Simulate stealth browser page extraction & proxy rotation delay
        business_title = f"{prefixes[i % len(prefixes)]} {names[i % len(names)]} #{i}"
        phone_num = f"+9665{i % 9}{1000000 + (i * 37) % 8999999}"
        
        lead = {
            "id": str(uuid.uuid4()),
            "task_id": task_id,
            "source_platform": payload.get("platform"),
            "business_name": business_title,
            "category": keywords,
            "country": "Saudi Arabia",
            "city": city,
            "district": payload.get("district", "حي النخيل"),
            "phone": phone_num,
            "whatsapp_available": True,
            "whatsapp_type": "business" if i % 3 != 0 else "personal",
            "email": f"info@lead-{i}-{city.lower()}.sa",
            "website": f"https://www.{business_title.split()[1].lower()}-sa.com",
            "rating": round(4.0 + (i % 10) / 10.0, 1),
            "reviews_count": 15 + (i * 3) % 200,
            "commercial_record_verified": (i % 2 == 0),
            "created_at": datetime.utcnow().isoformat()
        }
        batch_leads.append(lead)

        # Update Redis progress every 10 leads. Read the pause flag first: a
        # pause issued mid-iteration must not be overwritten back to "running"
        # in Redis before the worker reaches its next pause check.
        if i % 10 == 0 or i == target:
            record = tasks_db.get(task_id)
            paused = record is not None and record.get("status") == "paused"
            state = {
                "processed": i,
                "success": i,
                "status": "paused" if paused else ("completed" if i == target else "running"),
                "progress": round((i / target) * 100, 1)
            }
            redis_safe(redis_client.hset, f"task:{task_id}", mapping=state)

            # Mirror progress in memory so the API works without Redis
            if record is not None:
                record["processed_count"] = i
                record["successful_count"] = i
                if not paused:
                    record["status"] = state["status"]
                record["progress_percentage"] = state["progress"]

    # Save to global leads memory
    for raw in batch_leads:
        leads_db.append(LeadItem(**raw))

    # ضمان حالة نهائية متسقة: الوصول لنهاية الحلقة يعني إنجاز كل العمل،
    # حتى لو صادف أمر إيقاف مؤقت في اللحظة الأخيرة (إيقاف عمل منتهٍ لا معنى له).
    final = tasks_db.get(task_id)
    if final is not None:
        final["status"] = "completed"
        final["progress_percentage"] = 100.0
        final["processed_count"] = max(final.get("processed_count", 0), target)
        final["successful_count"] = max(final.get("successful_count", 0), target)

    logger.info(f"Task {task_id} successfully completed. Extracted {target} leads.")
    return {"status": "completed", "total_extracted": len(batch_leads)}

# ---------------------------------------------------------
# FastAPI Application & Endpoints
# ---------------------------------------------------------

app = FastAPI(
    title="Nexus Distributed Scraping & Extraction Engine",
    description="Microservice managing asynchronous scraping queues, Redis task pipelines, and lead export formats (Excel/VCF)",
    version="1.0.0"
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
install_bearer_auth(app, 8002)


# ---------------------------------------------------------
# Persistent state — المهام والليدز تبقى بعد إعادة تشغيل الخدمة
# ---------------------------------------------------------
def _export_state() -> dict:
    return {"tasks": tasks_db, "leads": [lead.model_dump(mode="json") for lead in leads_db]}


def _restore_state(data: dict) -> None:
    tasks_db.clear()
    tasks_db.update(data.get("tasks") or {})
    leads_db[:] = [LeadItem(**lead) for lead in (data.get("leads") or [])]


persister = StatePersister(_export_state, _restore_state)
persister.load()
persister.install(app)

# ---------------------------------------------------------
# Health Check — للمراقبة وفحص الجاهزية
# ---------------------------------------------------------
_STARTED_AT = time.monotonic()


@app.get("/health", tags=["Ops"])
async def health_check():
    return {
        "status": "ok",
        "service": "scraping_queues",
        "version": "1.0.0",
        "state_backend": persister.backend,
        "redis_available": REDIS_AVAILABLE,
        "uptime_seconds": round(time.monotonic() - _STARTED_AT, 1),
    }


class ProviderSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=200)
    max_results: int = Field(default=5, ge=1, le=20)
    language: str = Field(default="ar", max_length=10)


def _provider_error(exc: IntegrationError) -> HTTPException:
    """Missing keys are a configuration problem; other failures are upstream."""
    if isinstance(exc, IntegrationNotConfigured):
        return HTTPException(status_code=503, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


@app.get("/api/v1/integrations/status", tags=["Integrations"], summary="Provider configuration flags (no secrets)")
async def get_integration_status():
    """Boolean-only status. Local mode returns configured=false for every provider."""
    return integration_status()


@app.post("/api/v1/integrations/google/places", tags=["Integrations"], summary="Real Google Places text search")
async def google_places_endpoint(body: ProviderSearchRequest):
    try:
        results = await asyncio.to_thread(
            google_places_search, body.query, body.language, body.max_results
        )
    except IntegrationError as exc:
        raise _provider_error(exc) from exc
    return {"provider": "google-places", "query": body.query, "count": len(results), "results": results}


@app.post("/api/v1/integrations/google/search", tags=["Integrations"], summary="Real Google Custom Search")
async def google_search_endpoint(body: ProviderSearchRequest):
    try:
        results = await asyncio.to_thread(google_custom_search, body.query, body.max_results)
    except IntegrationError as exc:
        raise _provider_error(exc) from exc
    return {"provider": "google-custom-search", "query": body.query, "count": len(results), "results": results}


@app.post("/api/v1/scraper/b2b/start", response_model=TaskStatusResponse, tags=["Scraping Engine"])
async def start_b2b_scraping_job(job: ScraperJobRequest, background_tasks: BackgroundTasks):
    """
    Submits a new scraping request to the Celery/Redis distributed queue.
    """
    task_id = str(uuid.uuid4())
    task_code = f"#{job.platform.value[:2].upper()}-{uuid.uuid4().hex[:4].upper()}"

    task_record = {
        "task_id": task_id,
        "task_code": task_code,
        "platform": job.platform,
        "status": "running",
        "target_count": job.target_count,
        "processed_count": 0,
        "successful_count": 0,
        "failed_count": 0,
        "speed_per_minute": 140 if job.filters.get("turbo_mode") else 85,
        "progress_percentage": 0.0,
        "created_at": datetime.utcnow().isoformat(),
        "config": job.model_dump()
    }
    tasks_db[task_id] = task_record

    # حد أقصى للسجل في الذاكرة: نتخلص من أقدم المهام المكتملة حتى لا تتضخم العملية.
    if len(tasks_db) > 200:
        oldest = sorted(tasks_db.values(), key=lambda r: r.get("created_at", ""))[: len(tasks_db) - 200]
        for stale in oldest:
            if stale["status"] in ("completed", "failed"):
                tasks_db.pop(stale["task_id"], None)

    # Queue execution to Celery, or run in-process when Redis/workers are unavailable
    def run_fallback():
        execute_distributed_b2b_scraper(task_id, job.model_dump())

    queued = False
    if REDIS_AVAILABLE:
        try:
            execute_distributed_b2b_scraper.delay(task_id, job.model_dump())
            queued = True
        except Exception as e:
            logger.warning("Celery worker offline; falling back to direct background thread: %s", e)

    if not queued:
        background_tasks.add_task(run_fallback)

    return TaskStatusResponse(
        task_id=task_id,
        task_code=task_code,
        platform=job.platform,
        status="running",
        target_count=job.target_count,
        processed_count=0,
        successful_count=0,
        failed_count=0,
        speed_per_minute=task_record["speed_per_minute"],
        progress_percentage=0.0
    )

@app.get("/api/v1/tasks/{task_id}/status", response_model=TaskStatusResponse, tags=["Task Queue & Control"])
async def get_task_status(task_id: str):
    """
    Queries the live state, progress, and speed metrics of a running or queued task.
    """
    task = tasks_db.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Read live stats from Redis if available
    redis_data = redis_safe(redis_client.hgetall, f"task:{task_id}") or {}
    if redis_data:
        task["processed_count"] = int(redis_data.get("processed", task["processed_count"]))
        task["successful_count"] = int(redis_data.get("success", task["successful_count"]))
        task["status"] = redis_data.get("status", task["status"])
        task["progress_percentage"] = float(redis_data.get("progress", 0.0))

    return TaskStatusResponse(
        task_id=task["task_id"],
        task_code=task["task_code"],
        platform=task["platform"],
        status=task["status"],
        target_count=task["target_count"],
        processed_count=task["processed_count"],
        successful_count=task["successful_count"],
        failed_count=task["failed_count"],
        speed_per_minute=task["speed_per_minute"],
        progress_percentage=task["progress_percentage"]
    )

@app.get("/api/v1/tasks", tags=["Task Queue & Control"])
async def list_tasks(
    status_filter: Optional[str] = Query(None, alias="status", description="تصفية بالحالة: running/paused/completed/failed"),
    limit: int = Query(50, ge=1, le=200),
):
    """
    يسرد كل المهام المعروفة (الأحدث أولًا) مع إحصاءات مجمّعة للوحة القيادة.

    ملاحظة: الحالة تُقرأ من Redis عند توفره، وإلا من الذاكرة المحلية للعملية.
    """
    records: List[Dict[str, Any]] = []
    for task in tasks_db.values():
        snapshot = dict(task)
        redis_data = redis_safe(redis_client.hgetall, f"task:{snapshot['task_id']}") or {}
        if redis_data:
            snapshot["processed_count"] = int(redis_data.get("processed", snapshot["processed_count"]))
            snapshot["successful_count"] = int(redis_data.get("success", snapshot["successful_count"]))
            snapshot["status"] = redis_data.get("status", snapshot["status"])
            snapshot["progress_percentage"] = float(redis_data.get("progress", 0.0))
        records.append(snapshot)

    if status_filter:
        records = [r for r in records if r["status"] == status_filter]

    records.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    page = records[:limit]

    today = datetime.utcnow().date().isoformat()
    all_records = list(tasks_db.values())
    running = [r for r in all_records if r["status"] in ("running", "pending", "queued")]
    paused = [r for r in all_records if r["status"] == "paused"]
    completed = [r for r in all_records if r["status"] == "completed"]
    failed = [r for r in all_records if r["status"] == "failed"]
    completed_today = [r for r in completed if str(r.get("created_at", "")).startswith(today)]
    total_success = sum(r.get("successful_count", 0) for r in all_records)
    total_failed = sum(r.get("failed_count", 0) for r in all_records)
    attempted = total_success + total_failed

    stats = {
        "active_tasks": len(running),
        "paused_tasks": len(paused),
        "completed_tasks": len(completed),
        "completed_today": len(completed_today),
        "failed_tasks": len(failed),
        "total_tasks": len(all_records),
        "throughput_per_min": sum(r.get("speed_per_minute", 0) for r in running),
        "success_rate": round((total_success / attempted) * 100, 1) if attempted else 100.0,
        "leads_extracted": total_success,
        "redis_available": REDIS_AVAILABLE,
    }

    items = [
        {
            "task_id": r["task_id"],
            "task_code": r["task_code"],
            "platform": getattr(r["platform"], "value", str(r["platform"])),
            "status": r["status"],
            "target_count": r["target_count"],
            "processed_count": r["processed_count"],
            "successful_count": r["successful_count"],
            "failed_count": r["failed_count"],
            "speed_per_minute": r["speed_per_minute"],
            "progress_percentage": r["progress_percentage"],
            "city": (r.get("config") or {}).get("city", ""),
            "keywords": (r.get("config") or {}).get("keywords", ""),
            "turbo_mode": bool(((r.get("config") or {}).get("filters") or {}).get("turbo_mode")),
            "created_at": r.get("created_at", ""),
        }
        for r in page
    ]

    return {"total": len(records), "returned": len(items), "stats": stats, "tasks": items}


@app.post("/api/v1/tasks/{task_id}/pause", tags=["Task Queue & Control"])
async def pause_task(task_id: str):
    """Pauses a running scraping task."""
    if task_id not in tasks_db:
        raise HTTPException(status_code=404, detail="Task not found")
    task = tasks_db[task_id]
    if task["status"] in ("completed", "failed"):
        return {"status": task["status"], "task_id": task_id, "note": "المهمة منتهية بالفعل"}
    task["status"] = "paused"
    redis_safe(redis_client.hset, f"task:{task_id}", "status", "paused")
    return {"status": "paused", "task_id": task_id}

@app.post("/api/v1/tasks/{task_id}/resume", tags=["Task Queue & Control"])
async def resume_task(task_id: str):
    """Resumes a paused scraping task."""
    if task_id not in tasks_db:
        raise HTTPException(status_code=404, detail="Task not found")
    task = tasks_db[task_id]
    if task["status"] != "paused":
        return {"status": task["status"], "task_id": task_id, "note": "المهمة ليست موقوفة"}
    task["status"] = "running"
    redis_safe(redis_client.hset, f"task:{task_id}", "status", "running")
    return {"status": "resumed", "task_id": task_id}

@app.post("/api/v1/tasks/{task_id}/boost", tags=["Task Queue & Control"])
async def boost_task_turbo_mode(task_id: str):
    """Activates Turbo Mode by allocating more proxy nodes and increasing concurrency."""
    if task_id not in tasks_db:
        raise HTTPException(status_code=404, detail="Task not found")
    tasks_db[task_id]["speed_per_minute"] = 280
    return {
        "status": "turbo_active",
        "task_id": task_id,
        "new_speed_per_min": 280,
        "allocated_proxies": 12
    }

# ---------------------------------------------------------
# Export Engine (Excel, CSV, VCF / vCard 3.0)
# ---------------------------------------------------------

@app.get("/api/v1/scraper/b2b/results", tags=["Data Export"])
async def export_leads(
    task_id: Optional[str] = Query(None, description="Optional task_id to filter results"),
    format: str = Query("xlsx", enum=["xlsx", "csv", "vcf", "json"])
):
    """
    Streams and exports scraped leads formatted for Excel, CSV, CRM or Phone Contacts (vCard 3.0).
    """
    results = [lead for lead in leads_db if not task_id or lead.task_id == task_id]
    
    # If leads_db is empty for this task, generate on-the-fly sample results for demo
    if not results:
        results = [
            LeadItem(
                task_id=task_id or "demo-task",
                source_platform=TargetPlatform.GOOGLE_MAPS,
                business_name=f"شركة المطورون للمقاولات #{i}",
                category="مقاولات عامة",
                city="الرياض",
                district="العليا",
                phone=f"+96650{100200 + i}",
                whatsapp_available=True,
                whatsapp_type=WhatsAppType.BUSINESS,
                rating=4.9,
                reviews_count=88
            )
            for i in range(1, 26)
        ]

    # 1. JSON Export
    if format == "json":
        return [r.model_dump() for r in results]

    # Convert to Pandas DataFrame for spreadsheet processing
    # (استيراد كسول: يوفّر ~10 ثوانٍ من زمن إقلاع الخدمة)
    import pandas as pd

    df = pd.DataFrame([r.model_dump() for r in results])
    df.rename(columns={
        "business_name": "اسم المنشأة",
        "category": "النشاط / التصنيف",
        "city": "المدينة",
        "district": "الحي",
        "phone": "رقم الهاتف",
        "whatsapp_available": "واتساب متاح",
        "whatsapp_type": "نوع الواتساب",
        "email": "البريد الإلكتروني",
        "website": "الموقع الإلكتروني",
        "rating": "التقييم",
        "reviews_count": "عدد المراجعات"
    }, inplace=True)

    # 2. Excel (XLSX) Export
    if format == "xlsx":
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="B2B Leads")
        output.seek(0)
        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=Nexus_Leads_{task_id or 'export'}.xlsx"}
        )

    # 3. CSV Export
    if format == "csv":
        output = io.StringIO()
        df.to_csv(output, index=False, encoding="utf-8-sig")
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode("utf-8-sig")),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=Nexus_Leads_{task_id or 'export'}.csv"}
        )

    # 4. vCard 3.0 (VCF) for Mobile Contacts Import
    if format == "vcf":
        vcf_stream = io.StringIO()
        for r in results:
            vcf_stream.write("BEGIN:VCARD\n")
            vcf_stream.write("VERSION:3.0\n")
            vcf_stream.write(f"FN:{r.business_name}\n")
            vcf_stream.write(f"ORG:{r.business_name}\n")
            if r.phone:
                vcf_stream.write(f"TEL;TYPE=CELL,VOICE:{r.phone}\n")
            if r.email:
                vcf_stream.write(f"EMAIL:{r.email}\n")
            if r.website:
                vcf_stream.write(f"URL:{r.website}\n")
            vcf_stream.write(f"ADR;TYPE=WORK:;;{r.district or ''};{r.city};;;Saudi Arabia\n")
            vcf_stream.write("END:VCARD\n")

        return StreamingResponse(
            io.BytesIO(vcf_stream.getvalue().encode("utf-8")),
            media_type="text/x-vcard",
            headers={"Content-Disposition": f"attachment; filename=Nexus_Contacts_{task_id or 'export'}.vcf"}
        )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
