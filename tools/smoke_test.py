#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nexus Lead & Social Suite — فحص صحة شامل (Smoke Test)
=====================================================
يتحقق من أن الخدمات الأربع + الواجهة تعمل فعليًا، وأن الشاشات المربوطة
تنفّذ تدفقها الحقيقي (B2B + WebSocket + Backup/DR) بدون متصفح.

التشغيل:
    .venv\\Scripts\\python.exe tools\\smoke_test.py
    .venv\\Scripts\\python.exe tools\\smoke_test.py --skip-b2b
    .venv\\Scripts\\python.exe tools\\smoke_test.py --b2b-target 120 --verbose

الخروج: 0 = كل الفحوصات ناجحة، 1 = يوجد فشل.
"""

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
SCREENS = ROOT / "frontend" / "screens"

OK = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"

results = []  # (name, status, detail)


def record(name, status, detail=""):
    results.append((name, status, detail))


def check(name):
    """ديكوريتور بسيط: يمنع استثناء واحد من إسقاط كل الفحص."""

    def wrap(fn):
        def runner(*args, **kwargs):
            started = time.perf_counter()
            try:
                detail = fn(*args, **kwargs) or ""
                ms = (time.perf_counter() - started) * 1000
                record(name, OK, f"{detail}  ({ms:.0f}ms)")
            except AssertionError as e:
                record(name, FAIL, str(e))
            except Exception as e:  # noqa: BLE001
                record(name, FAIL, f"{type(e).__name__}: {e}")
        runner.__name__ = fn.__name__
        return runner

    return wrap


# --------------------------------------------------------------------------
# فحوصات الخدمات
# --------------------------------------------------------------------------


@check("health · /health على الخدمات الأربع")
def check_health(base):
    parts = []
    for port, name in (
        (8001, "anti_ban_gateway"),
        (8002, "scraping_queues"),
        (8003, "whatsapp_dispatcher"),
        (8004, "backup_dr"),
    ):
        r = httpx.get(f"{base}:{port}/health", timeout=10)
        assert r.status_code == 200, f"{name} → HTTP {r.status_code}"
        d = r.json()
        assert d.get("status") == "ok", f"{name} → {d}"
        assert d.get("service") == name, f"{name} → service={d.get('service')}"
        assert isinstance(d.get("uptime_seconds"), (int, float)), f"{name} بلا uptime"
        backend = d.get("state_backend")
        assert backend in ("postgres", "json", "filesystem"), f"{name} → state_backend={backend}"
        parts.append(f"{name.split('_')[0]} {d['uptime_seconds']:.0f}s/{backend[:2]}")
    return " · ".join(parts)


@check("anti-ban · /proxies/status")
def check_anti_ban(base):
    r = httpx.get(f"{base}:8001/api/v1/security/proxies/status", timeout=10)
    assert r.status_code == 200, f"HTTP {r.status_code}"
    d = r.json()
    for k in ("total_nodes", "active_nodes", "average_ping_ms"):
        assert k in d, f"الحقل {k} مفقود"
    assert d["total_nodes"] > 0, "لا توجد عُقد"
    assert d["active_nodes"] <= d["total_nodes"], "active > total"
    return f"{d['active_nodes']}/{d['total_nodes']} عقدة · {d['average_ping_ms']}ms"


@check("scraping · /openapi.json")
def check_scraping_openapi(base):
    r = httpx.get(f"{base}:8002/openapi.json", timeout=10)
    assert r.status_code == 200, f"HTTP {r.status_code}"
    paths = r.json().get("paths", {})
    assert "/api/v1/scraper/b2b/start" in paths, "مسار البدء مفقود"
    return f"{len(paths)} مسار"


@check("whatsapp · /channels")
def check_channels(base):
    r = httpx.get(f"{base}:8003/api/v1/whatsapp/channels", timeout=10)
    assert r.status_code == 200, f"HTTP {r.status_code}"
    d = r.json()
    chans = d.get("channels") or []
    assert d.get("total_channels", 0) > 0, "لا توجد قنوات"
    assert chans, "قائمة القنوات فارغة"
    h = chans[0].get("health_score")
    assert isinstance(h, (int, float)), "health_score ليس رقمًا"
    return f"{d['total_channels']} قناة · أعلى صحة {max(c['health_score'] for c in chans):.1f}%"


@check("accounts · سجل الحسابات + فحص + TOTP + تدوير عقدة")
def check_accounts(base):
    b = f"{base}:8001"
    d = httpx.get(f"{b}/api/v1/accounts/", timeout=10).json()
    assert d["total"] > 0, "لا توجد حسابات في السجل"
    stats = d["stats"]
    for key in ("total", "active", "ready", "resting", "with_totp", "totp_coverage",
                "proxy_nodes", "proxy_active", "proxy_rotations", "avg_health"):
        assert key in stats, f"إحصاء مفقود: {key}"
    first = d["accounts"][0]
    assert first["proxy"] and first["proxy"]["ip"], "الحساب غير مرتبط بعقدة بروكسي"

    with_totp = next((a for a in d["accounts"] if a["has_totp"]), None)
    assert with_totp, "لا حساب بمفتاح TOTP"
    t = httpx.get(f"{b}/api/v1/accounts/{with_totp['id']}/totp", timeout=10).json()["data"]
    assert len(str(t["otp_code"])) == 6 and str(t["otp_code"]).isdigit(), f"رمز غير صالح: {t}"
    assert 1 <= t["remaining_sec"] <= 30, f"عدّاد غير صالح: {t['remaining_sec']}"

    chk = httpx.post(f"{b}/api/v1/accounts/{first['id']}/check", timeout=10).json()
    assert chk["ok"], f"فحص الحساب فشل: {chk['checks']}"
    assert len(chk["checks"]) == 3, "عدد الفحوصات غير متوقع"

    ident = f"smoke_{int(time.time())}"
    created = httpx.post(
        f"{b}/api/v1/accounts/",
        json={"platform": "telegram", "account_identifier": ident, "totp_secret": "JBSWY3DPEHPK3PXP"},
        timeout=10,
    ).json()
    assert created["id"] and created["data"]["identifier"] == ident, "فشل ربط الحساب"
    node_id = created["data"]["proxy_id"]
    before_ip = created["data"]["proxy"]["ip"]

    rot = httpx.post(f"{b}/api/v1/security/proxies/{node_id}/rotate", timeout=10).json()["data"]
    assert rot["new_ip"] != before_ip, "التدوير لم يغيّر العنوان"
    assert rot["rotations"] >= 1, "عدّاد التدوير لم يزد"

    httpx.delete(f"{b}/api/v1/accounts/{created['id']}", timeout=10)
    after = httpx.get(f"{b}/api/v1/accounts/", timeout=10).json()
    assert after["total"] == d["total"], "الحذف لم يُحدّث السجل"
    return (
        f"{d['total']} حساب · 2FA {stats['with_totp']}/{stats['total']} · "
        f"{stats['proxy_active']}/{stats['proxy_nodes']} عقدة · تدوير {rot['new_ip']}"
    )


@check("CORS · preflight على :8002")
def check_cors(base):
    r = httpx.options(
        f"{base}:8002/api/v1/scraper/b2b/start",
        headers={
            "Origin": f"{base}:8080",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
        timeout=10,
    )
    assert r.status_code in (200, 204), f"HTTP {r.status_code}"
    allow = r.headers.get("access-control-allow-origin", "")
    assert allow, "لا يوجد Access-Control-Allow-Origin (المتصفح سيمنع الطلب)"
    return f"allow-origin={allow}"


# --------------------------------------------------------------------------
# WebSocket
# --------------------------------------------------------------------------


@check("whatsapp · WS live-feed + ping")
def check_websocket(base):
    import websockets

    host = base.replace("http://", "")
    uri = f"ws://{host}:8003/ws/v1/live-feed"

    async def run():
        async with websockets.connect(uri, open_timeout=10, close_timeout=5) as ws:
            hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            assert hello.get("type") == "connection_established", f"أول رسالة: {hello}"
            t0 = time.perf_counter()
            await ws.send(json.dumps({"action": "ping"}))
            for _ in range(6):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                if msg.get("type") == "pong":
                    return (time.perf_counter() - t0) * 1000, hello
            raise AssertionError("لم يصل pong")

    rtt, hello = asyncio.run(run())
    return f"RTT {rtt:.1f}ms · {hello.get('active_warm_channels', 0)} قناة جاهزة"


# --------------------------------------------------------------------------
# حملات الواتساب + مزرعة الالتقاط
# --------------------------------------------------------------------------


@check("whatsapp · حملة → إيقاف → استئناف + التقاط ليدز")
def check_campaigns_farm(base):
    recips = [
        {"name": f"عميل {i}", "company": f"شركة {i}", "phone": f"+96650000{i:04d}"}
        for i in range(1, 9)
    ]
    r = httpx.post(
        f"{base}:8003/api/v1/whatsapp/campaigns/send",
        json={
            "name": "حملة فحص آلي",
            "recipients": recips,
            "message_template": "مرحبًا {الاسم} من {الشركة}",
            "human_jitter_min_sec": 10,
            "human_jitter_max_sec": 12,
        },
        timeout=30,
    )
    assert r.status_code == 200, f"send HTTP {r.status_code}: {r.text[:200]}"
    cid = r.json()["campaign_id"]

    # 1) انتظر تقدّمًا فعليًا قبل الإيقاف
    deadline = time.time() + 30
    cur = None
    while time.time() < deadline:
        cur = httpx.get(f"{base}:8003/api/v1/whatsapp/campaigns/{cid}", timeout=10).json()
        if cur["sent_count"] >= 2:
            break
        time.sleep(0.3)
    assert cur and cur["sent_count"] >= 2, f"لم يتقدم الإرسال: {cur}"

    # 2) إيقاف مؤقت → يجب أن يتجمّد العد فعليًا
    pause = httpx.post(f"{base}:8003/api/v1/whatsapp/campaigns/{cid}/pause", timeout=10)
    assert pause.status_code == 200, f"pause HTTP {pause.status_code}"
    assert pause.json()["status"] == "paused", pause.json()
    frozen = httpx.get(f"{base}:8003/api/v1/whatsapp/campaigns/{cid}", timeout=10).json()
    assert frozen["status"] == "paused", frozen["status"]
    time.sleep(2.0)
    still = httpx.get(f"{base}:8003/api/v1/whatsapp/campaigns/{cid}", timeout=10).json()
    assert still["sent_count"] == frozen["sent_count"], (
        f"تجاوز الإيقاف: {frozen['sent_count']} → {still['sent_count']}"
    )

    # 3) استئناف ثم إكمال كامل
    resume = httpx.post(f"{base}:8003/api/v1/whatsapp/campaigns/{cid}/resume", timeout=10)
    assert resume.status_code == 200, f"resume HTTP {resume.status_code}"
    assert resume.json()["status"] == "running", resume.json()

    deadline = time.time() + 45
    final = still
    while time.time() < deadline:
        final = httpx.get(f"{base}:8003/api/v1/whatsapp/campaigns/{cid}", timeout=10).json()
        if final["status"] == "completed":
            break
        time.sleep(0.5)
    assert final["status"] == "completed", f"الحالة النهائية: {final['status']}"
    assert final["sent_count"] == len(recips), f"{final['sent_count']} != {len(recips)}"

    # 4) مزرعة الالتقاط (AI Snatcher) → مهمة حقيقية وليدز محفوظة
    farm = httpx.post(
        f"{base}:8003/api/v1/farm/snatcher/start",
        json={
            "platform": "instagram",
            "target_account_or_url": "https://instagram.com/competitor_sa",
            "target_count": 5,
        },
        timeout=20,
    )
    assert farm.status_code == 200, f"farm HTTP {farm.status_code}: {farm.text[:200]}"
    tid = farm.json()["task_id"]

    deadline = time.time() + 30
    task, listing = None, {}
    while time.time() < deadline:
        listing = httpx.get(f"{base}:8003/api/v1/farm/tasks", timeout=10).json()
        task = next((t for t in listing["tasks"] if t["task_id"] == tid), None)
        if task and task["status"] == "completed":
            break
        time.sleep(0.5)
    assert task and task["status"] == "completed", f"مهمة الالتقاط: {task}"
    assert task["captured_count"] == 5, task
    assert listing["leads_total"] >= 5, listing.get("stats")
    return (
        f"حملة {len(recips)}/{len(recips)} · إيقاف محترم · "
        f"التقاط {task['captured_count']} ليد"
    )


@check("security · أحداث حقيقية + بث WS على :8001")
def check_security_events(base):
    import websockets

    host = base.replace("http://", "")
    uri = f"ws://{host}:8001/ws/v1/security-events"
    accounts = httpx.get(f"{base}:8001/api/v1/accounts/", timeout=10).json()
    acc = accounts["accounts"][0]

    async def run():
        async with websockets.connect(uri, open_timeout=10, close_timeout=5) as ws:
            hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            assert hello.get("type") == "connection_established", f"أول رسالة: {hello}"
            await ws.send("ping")
            got_pong = False
            for _ in range(5):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                if msg.get("type") == "pong":
                    got_pong = True
                    break
            assert got_pong, "لم يصل pong من بث الأحداث"

            checked = httpx.post(
                f"{base}:8001/api/v1/accounts/{acc['id']}/check", timeout=15
            ).json()
            assert checked.get("ok") in (True, False), checked
            for _ in range(8):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                if msg.get("type") == "security_event":
                    ev = msg["event"]
                    assert ev["type"] == "account_checked", ev
                    assert ev["account_id"] == acc["id"], ev
                    return ev
            raise AssertionError("لم يُبث حدث الفحص")

    ev = asyncio.run(run())
    snapshot = httpx.get(f"{base}:8001/api/v1/security/events?limit=5", timeout=10).json()
    assert snapshot["total"] >= 1, snapshot
    assert snapshot["by_type"].get("account_checked", 0) >= 1, snapshot["by_type"]
    return f"{ev['event_id']} · {ev['severity']} · {snapshot['total']} حدث محفوظ"


# --------------------------------------------------------------------------
# تدفق B2B الكامل
# --------------------------------------------------------------------------


@check("b2b · بدء → تقدم → تصدير XLSX")
def check_b2b(base, target=120, timeout_s=150):
    payload = {
        "platform": "google_maps",
        "keywords": "شركات مقاولات واستشارات هندسية",
        "country": "SA",
        "city": "الرياض",
        "target_count": target,
        "filters": {"require_phone": True, "min_rating": 4.0, "turbo_mode": True},
    }
    r = httpx.post(f"{base}:8002/api/v1/scraper/b2b/start", json=payload, timeout=20)
    assert r.status_code == 200, f"start HTTP {r.status_code}: {r.text[:200]}"
    task = r.json()
    tid = task["task_id"]
    assert task.get("status") in ("pending", "running"), task.get("status")

    deadline = time.time() + timeout_s
    seen = 0
    last = None
    while time.time() < deadline:
        s = httpx.get(f"{base}:8002/api/v1/tasks/{tid}/status", timeout=10).json()
        last = s
        seen = max(seen, s.get("processed_count", 0))
        if s.get("status") in ("completed", "failed"):
            break
        time.sleep(0.5)

    assert last, "لا توجد استجابة من المتابعة"
    assert last["status"] == "completed", f"الحالة النهائية: {last['status']} ({seen}/{target})"
    assert last["processed_count"] == target, f"{last['processed_count']} != {target}"

    exp = httpx.get(f"{base}:8002/api/v1/scraper/b2b/results", params={"task_id": tid}, timeout=60)
    assert exp.status_code == 200, f"export HTTP {exp.status_code}"
    body = exp.content
    assert body[:2] == b"PK", "الملف ليس ZIP/XLSX صالح"
    ctype = exp.headers.get("content-type", "")
    assert "spreadsheetml" in ctype, f"content-type غير متوقع: {ctype}"
    return f"{target}/{target} · {len(body) / 1024:.1f} KB · xlsx صالح"


@check("tasks · دورة حياة كاملة (بدء → إيقاف → استئناف → تصدير)")
def check_tasks_lifecycle(base, target=1500):
    payload = {
        "platform": "google_maps",
        "keywords": "اختبار آلي لدورة المهام",
        "city": "الرياض",
        "target_count": target,
        "filters": {"require_phone": True, "turbo_mode": True},
    }
    r = httpx.post(f"{base}:8002/api/v1/scraper/b2b/start", json=payload, timeout=20)
    assert r.status_code == 200, f"start HTTP {r.status_code}: {r.text[:200]}"
    tid = r.json()["task_id"]

    def status():
        resp = httpx.get(f"{base}:8002/api/v1/tasks/{tid}/status", timeout=10)
        assert resp.status_code == 200, f"status HTTP {resp.status_code}"
        return resp.json()

    # 1) انتظر بدء التقدم فعليًا
    deadline = time.time() + 40
    while status()["processed_count"] < 3 and time.time() < deadline:
        time.sleep(0.2)

    # 2) القائمة يجب أن تُظهر المهمة والإحصاءات
    listing = httpx.get(f"{base}:8002/api/v1/tasks", timeout=10)
    assert listing.status_code == 200, f"tasks HTTP {listing.status_code}"
    body = listing.json()
    for k in ("total", "returned", "stats", "tasks"):
        assert k in body, f"حقل {k} مفقود من /api/v1/tasks"
    assert tid in [t["task_id"] for t in body["tasks"]], "المهمة لا تظهر في القائمة"
    assert body["stats"]["total_tasks"] >= 1, "الإحصاءات لا تعكس المهام"

    # 3) إيقاف مؤقت — يجب أن يتجمّد التقدم فعلًا (يمنع خلل تجاوز العامل للحالة)
    assert httpx.post(f"{base}:8002/api/v1/tasks/{tid}/pause", timeout=10).status_code == 200
    frozen = None
    for _ in range(30):
        s = status()
        if s["status"] == "paused":
            frozen = s["processed_count"]
            break
        time.sleep(0.2)
    assert s["status"] == "paused", f"لم تُوقف المهمة: {s['status']}"
    assert frozen < target, f"الإيقاف جاء بعد اكتمال العمل ({frozen}/{target})"
    time.sleep(1.5)
    after = status()
    assert after["processed_count"] == frozen, (
        f"التقدم لم يتجمد عند الإيقاف: {frozen} → {after['processed_count']}"
    )

    # 4) استئناف حتى الاكتمال
    assert httpx.post(f"{base}:8002/api/v1/tasks/{tid}/resume", timeout=10).status_code == 200
    deadline = time.time() + 90
    s = status()
    while s["status"] not in ("completed", "failed") and time.time() < deadline:
        time.sleep(0.25)
        s = status()
    assert s["status"] == "completed", f"الحالة النهائية: {s['status']} ({s['processed_count']}/{target})"
    assert s["processed_count"] == target, f"{s['processed_count']} != {target}"

    # 5) تصدير XLSX خاص بهذه المهمة
    exp = httpx.get(
        f"{base}:8002/api/v1/scraper/b2b/results",
        params={"task_id": tid, "format": "xlsx"},
        timeout=60,
    )
    assert exp.status_code == 200, f"export HTTP {exp.status_code}"
    assert exp.content[:2] == b"PK", "ملف التصدير ليس XLSX صالحًا"
    return f"{target}/{target} · تجمّد عند {frozen} · xlsx {len(exp.content) / 1024:.1f} KB"


# --------------------------------------------------------------------------
# النسخ الاحتياطي والتعافي من الكوارث
# --------------------------------------------------------------------------


@check("backup · نسخة → تحقق → استرجاع → تدريب DR")
def check_backup_dr(base):
    b = f"{base}:8004"
    health = httpx.get(f"{b}/health", timeout=10).json()
    before = health.get("backups", 0)

    created = httpx.post(f"{b}/api/v1/backups", params={"kind": "manual"}, timeout=300)
    assert created.status_code == 200, f"create HTTP {created.status_code}: {created.text[:200]}"
    rec = created.json()["backup"]
    assert rec["size_bytes"] > 1000, f"أرشيف صغير جدًا: {rec['size_bytes']}"
    assert len(rec.get("sha256", "")) == 64, "SHA-256 غير صالح"
    assert rec.get("entries", 0) >= 10, f"ملفات قليلة: {rec.get('entries')}"

    # نتحقق عبر API لا عبر القرص المحلي:inside Docker الأرشيف يعيش في حجم الحاوية.
    dl = httpx.get(f"{b}/api/v1/backups/{rec['id']}/download", timeout=120)
    assert dl.status_code == 200, f"download HTTP {dl.status_code}"
    assert dl.content[:2] == b"PK", "التنزيل ليس ZIP صالحًا"
    assert len(dl.content) == rec["size_bytes"], "حجم التنزيل لا يطابق الفهرس"
    assert "zip" in dl.headers.get("content-type", ""), dl.headers.get("content-type")

    ver = httpx.post(f"{b}/api/v1/backups/{rec['id']}/verify", timeout=180).json()
    assert ver["ok"], f"التحقق فشل: {ver.get('issues')}"
    assert ver["files_checked"] == ver["files_total"] > 0, "عدد البصمات غير متطابق"

    res = httpx.post(f"{b}/api/v1/backups/{rec['id']}/restore", timeout=300).json()
    assert res["ok"], f"الاسترجاع فشل: {res.get('mismatched')}"
    assert res["mode"] == "sandbox", "الاسترجاع لم يكن معزولًا"
    assert res.get("restored_to"), "مسار الاسترجاع المعزول غير معلن"
    assert res["verified_files"] == ver["files_total"], "بصمات الاسترجاع مختلفة"
    # فحص إضافي محلي فقط حين تكون الخدمة تكتب على نفس القرص (التشغيل بلا Docker).
    sandbox = ROOT / "backups" / "_sandbox" / rec["id"]
    if sandbox.exists():
        assert (sandbox / "manifest.json").exists(), "لم يُستخرج manifest.json"

    drill = httpx.post(f"{b}/api/v1/dr/drill", timeout=300).json()
    assert drill["status"] == "PASSED", f"التدريب: {drill['status']}"
    assert all(s["ok"] for s in drill["steps"]), f"خطوة فاشلة: {drill['steps']}"
    m = drill["metrics"]
    assert m["files_verified"] == m["files_total"] > 0, "بصمات التدريب غير مكتملة"
    assert m["rto_seconds"] > 0, "RTO غير مقاس"

    listing = httpx.get(f"{b}/api/v1/backups", timeout=30).json()
    stats = listing["stats"]
    assert stats["total"] >= before + 2, "الفهرس لا يعكس النسخ الجديدة"
    assert (stats.get("last_drill") or {}).get("drill_id") == drill["drill_id"], "سجل التدريب لم يُحفظ"
    assert stats.get("retention_days", 0) > 0 and stats.get("max_backups", 0) > 0

    httpx.delete(f"{b}/api/v1/backups/{rec['id']}", timeout=60)
    return (
        f"{rec['entries']} ملف · {rec['size_bytes'] / 1024:.1f} KB · "
        f"RTO {m['rto_seconds']}s · {m['files_verified']}/{m['files_total']} بصمة"
    )


# --------------------------------------------------------------------------
# الواجهة الثابتة
# --------------------------------------------------------------------------

WIRED_SCREENS = (
    "01_dashboard.html",
    "02_social_tools.html",
    "03_b2b_engine.html",
    "04_farm_automation.html",
    "05_whatsapp_center.html",
    "06_chrome_studio.html",
    "07_accounts_firewall.html",
    "08_competitors_ads.html",
    "09_task_engine.html",
    "10_sentinel_radar.html",
    "11_fingerprint_hub.html",
    "12_threat_stream.html",
    "13_cloud_backup_dr.html",
    "_extras/live_campaign_monitor.html",
    "_extras/social_platforms_queue.html",
    "_extras/whatsapp_center_alt.html",
    "_extras/marketing_automation_suite.html",
)


@check("static · الشاشات المربوطة تُصرّح بربطها")
def check_wired_screens(base):
    for name in WIRED_SCREENS:
        r = httpx.get(f"{base}:8080/screens/{name}", timeout=10)
        assert r.status_code == 200, f"{name} → HTTP {r.status_code}"
        assert 'data-nexus-bound="true"' in r.text, f"{name} بلا data-nexus-bound"
        assert "live-badge.js?v=" in r.text, f"{name} يحمّل الشارة بلا إصدار (كاش)"
    backup = httpx.get(f"{base}:8080/screens/13_cloud_backup_dr.html", timeout=10).text
    assert ":8004" in backup, "الشاشة 13 لا تشير إلى الخدمة :8004"
    assert "startRestoreSimulation" not in backup, "بقايا محاكاة في الشاشة 13"
    accounts = httpx.get(f"{base}:8080/screens/07_accounts_firewall.html", timeout=10).text
    assert ":8001" in accounts or "location.origin" in accounts, "الشاشة 07 لا تشير إلى الخدمة :8001 أو البوابة"
    assert "api/v1/accounts/" in accounts, "الشاشة 07 لا تستدعي سجل الحسابات"
    assert "setTimeout(() => {" not in accounts, "بقايا محاكاة فحص في الشاشة 07"
    farm = httpx.get(f"{base}:8080/screens/04_farm_automation.html", timeout=10).text
    assert ":8003" in farm or "location.origin" in farm, "الشاشة 04 لا تشير إلى خدمة الواتساب :8003 أو البوابة"
    assert "api/v1/whatsapp/campaigns/send" in farm, "الشاشة 04 لا تستدعي إطلاق الحملات"
    assert "api/v1/farm/snatcher/start" in farm, "الشاشة 04 لا تستدعي مزرعة الالتقاط"
    assert "ws/v1/live-feed" in farm, "الشاشة 04 لا تتصل ببث الأحداث الحقيقي"
    competitors = httpx.get(f"{base}:8080/screens/08_competitors_ads.html", timeout=10).text
    assert "api/v1/farm/tasks" in competitors, "الشاشة 08 لا تحمل مهام الالتقاط"
    assert "api/v1/farm/snatcher/start" in competitors, "الشاشة 08 لا تطلق الالتقاط"
    assert "ws/v1/live-feed" in competitors, "الشاشة 08 لا تتصل بالبث الحقيقي"
    studio = httpx.get(f"{base}:8080/screens/06_chrome_studio.html", timeout=10).text
    assert "api/v1/accounts/" in studio, "الشاشة 06 لا تستدعي سجل الحسابات"
    assert "security/proxies/" in studio, "الشاشة 06 لا تستدعي العُقد"
    assert "data-act=\"totp\"" in studio, "الشاشة 06 بلا رمز 2FA حقيقي"
    social = httpx.get(f"{base}:8080/screens/02_social_tools.html", timeout=10).text
    assert "api/v1/scraper/b2b/start" in social, "الشاشة 02 لا تطلق سحب B2B حقيقي"
    assert "api/v1/farm/snatcher/start" in social, "الشاشة 02 لا تطلق التقاط المنافسين"
    assert "api/v1/tasks?limit=" in social, "الشاشة 02 لا تراقب المهام الحقيقية"
    hub = httpx.get(f"{base}:8080/screens/11_fingerprint_hub.html", timeout=10).text
    assert ":8001" in hub, "الشاشة 11 لا تشير إلى الخدمة :8001"
    assert "api/v1/accounts/" in hub, "الشاشة 11 لا تستدعي سجل الحسابات"
    assert "security/proxies/" in hub, "الشاشة 11 لا تستدعي عُقد البروكسي"
    assert "otp_code" in hub, "الشاشة 11 لا تعرض رموز 2FA الحقيقية"
    radar = httpx.get(f"{base}:8080/screens/10_sentinel_radar.html", timeout=10).text
    assert "ws/v1/security-events" in radar, "الشاشة 10 لا تتصل ببث الأحداث"
    assert "api/v1/security/events" in radar, "الشاشة 10 لا تحمل لقطة الأحداث"
    stream = httpx.get(f"{base}:8080/screens/12_threat_stream.html", timeout=10).text
    assert "ws/v1/security-events" in stream, "الشاشة 12 لا تتصل ببث الأحداث"
    assert "scan-all" in stream, "الشاشة 12 بلا فحص شامل حقيقي"
    monitor = httpx.get(f"{base}:8080/screens/_extras/live_campaign_monitor.html", timeout=10).text
    assert "ws/v1/live-feed" in monitor, "مراقب الحملات لا يتصل بالبث الحقيقي"
    assert "api/v1/whatsapp/campaigns" in monitor, "مراقب الحملات لا يحمل الحملات الحقيقية"
    assert "# Nexus Lead & Social Suite - Frontend WebSocket" not in monitor, "بقايا توثيق Stitch المعطوب في مراقب الحملات"
    queue = httpx.get(f"{base}:8080/screens/_extras/social_platforms_queue.html", timeout=10).text
    assert "api/v1/tasks/" in queue, "شبكة المنصات لا تتحكم بالمهام الحقيقية"
    assert "api/v1/security/events" in queue, "شبكة المنصات بلا أحداث حقيقية"
    alt = httpx.get(f"{base}:8080/screens/_extras/whatsapp_center_alt.html", timeout=10).text
    assert "api/v1/whatsapp/campaigns/" in alt, "المركز البديل لا يتحكم بالحملات"
    assert "ws/v1/live-feed" in alt, "المركز البديل بلا بث حقيقي"
    marketing = httpx.get(f"{base}:8080/screens/_extras/marketing_automation_suite.html", timeout=10).text
    assert "api/v1/farm/snatcher/start" in marketing, "حزمة التسويق لا تطلق التقاطًا حقيقيًا"
    assert "api/v1/farm/tasks" in marketing, "حزمة التسويق بلا مهام مزرعة حقيقية"
    return f"{len(WIRED_SCREENS)} شاشة مصرّحة · أحداث :8001 + حملات :8003 + نسخ :8004"


@check("static · الشاشات + الشارة")
def check_screens(base):
    pages = sorted(SCREENS.glob("*.html")) + sorted((SCREENS / "_extras").glob("*.html"))
    assert pages, "لا توجد شاشات"
    missing_badge, broken = [], []
    checked = 0
    for p in pages:
        if p.name in ("index.html", "live.html"):
            continue
        checked += 1
        rel = p.relative_to(SCREENS).as_posix()
        r = httpx.get(f"{base}:8080/screens/{rel}", timeout=10)
        assert r.status_code == 200, f"{rel} → HTTP {r.status_code}"
        html = r.text
        if "live-badge.js" not in html:
            missing_badge.append(rel)
        for ref in re.findall(r'(?:src|href)="([^"]+)"', html):
            if ref.startswith(("http", "#", "mailto:", "data:", "//")):
                continue
            target = (p.parent / ref.split("?")[0]).resolve()
            if not target.exists():
                broken.append(f"{rel} → {ref}")
    assert not missing_badge, f"شارة مفقودة في: {missing_badge}"
    assert not broken, f"مراجع مكسورة: {broken[:5]}"
    return f"{checked} شاشة · 0 مرجع مكسور"


@check("static · live.html + index.html")
def check_console(base):
    for path in ("/screens/live.html", "/index.html"):
        r = httpx.get(f"{base}:8080{path}", timeout=10)
        assert r.status_code == 200, f"{path} → HTTP {r.status_code}"
    return "لوحة الحالة + الفهرس"


# --------------------------------------------------------------------------
# التشغيل
# --------------------------------------------------------------------------


def main():
    ap = argparse.ArgumentParser(description="فحص صحة Nexus Lead & Social Suite")
    ap.add_argument("--host", default="http://127.0.0.1", help="مضيف الخدمات")
    ap.add_argument("--b2b-target", type=int, default=120, help="عدد الشركات في فحص B2B")
    ap.add_argument("--b2b-timeout", type=int, default=150, help="مهلة فحص B2B بالثواني")
    ap.add_argument("--skip-b2b", action="store_true", help="تخطي تدفق السحب (أسرع)")
    ap.add_argument("--skip-backup", action="store_true", help="تخطي دورة النسخ الاحتياطي (أسرع)")
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    base = args.host.rstrip("/")
    print(f"\nNexus Lead & Social Suite — فحص الصحة   [{base}]\n" + "=" * 62)

    check_health(base)
    check_anti_ban(base)
    check_accounts(base)
    check_scraping_openapi(base)
    check_channels(base)
    check_cors(base)
    check_websocket(base)
    check_campaigns_farm(base)
    check_security_events(base)
    if args.skip_b2b:
        record("b2b · بدء → تقدم → تصدير XLSX", SKIP, "--skip-b2b")
        record("tasks · دورة حياة كاملة (بدء → إيقاف → استئناف → تصدير)", SKIP, "--skip-b2b")
    else:
        check_b2b(base, args.b2b_target, args.b2b_timeout)
        check_tasks_lifecycle(base)
    if args.skip_backup:
        record("backup · نسخة → تحقق → استرجاع → تدريب DR", SKIP, "--skip-backup")
    else:
        check_backup_dr(base)
    check_wired_screens(base)
    check_screens(base)
    check_console(base)

    width = max(len(n) for n, _, _ in results)
    for name, status, detail in results:
        mark = {"PASS": "✅", "FAIL": "❌", "SKIP": "⏭️ "}[status]
        print(f"  {mark}  {name.ljust(width)}  {detail}")

    failed = [r for r in results if r[1] == FAIL]
    skipped = [r for r in results if r[1] == SKIP]
    print("=" * 62)
    print(f"  {len(results) - len(failed) - len(skipped)} ناجح · {len(failed)} فاشل · {len(skipped)} متخطى\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
