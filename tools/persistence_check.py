#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
التحقق من بقاء الحالة بعد إعادة تشغيل الخدمات (حقيقي، بلا محاكاة).

الطريقة:
  1) شغّل: python tools/persistence_check.py before
     (يُجري تدويرًا + مهمة مزرعة + مهمة سحب، ويحفظ صورة الحالة)
  2) أعد تشغيل الخدمات: .\\run-local.ps1   (أو docker compose ... restart)
  3) شغّل: python tools/persistence_check.py after

الخروج: 0 = كل الحالة بقيت، 1 = فقدت بعض الحالة.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
SNAP = ROOT / ".persist_check_snapshot.json"


def rotations(base: str) -> int:
    d = httpx.get(f"{base}:8001/api/v1/security/proxies/status", timeout=10).json()
    return sum(int(n.get("total_rotations", 0)) for n in d["nodes"])


def accounts(base: str) -> int:
    return httpx.get(f"{base}:8001/api/v1/accounts/", timeout=10).json()["total"]


def farm(base: str) -> tuple[int, int]:
    d = httpx.get(f"{base}:8003/api/v1/farm/tasks", timeout=10).json()
    return d["total"], d["leads_total"]


def scraping(base: str) -> int:
    return httpx.get(f"{base}:8002/api/v1/tasks", timeout=10).json()["total"]


def before(base: str) -> None:
    a0 = accounts(base)
    r0 = rotations(base)
    rot = httpx.post(f"{base}:8001/api/v1/security/proxies/proxy-node-01/rotate", timeout=10)
    assert rot.status_code == 200, rot.text
    assert rotations(base) == r0 + 1, "rotation did not change real state"

    snatch = httpx.post(
        f"{base}:8003/api/v1/farm/snatcher/start",
        json={"platform": "instagram", "target_account_or_url": "https://instagram.com/persist_test",
              "target_count": 5},
        timeout=20,
    )
    assert snatch.status_code == 200, snatch.text

    scrape = httpx.post(
        f"{base}:8002/api/v1/scraper/b2b/start",
        json={"platform": "google_maps", "keywords": "persist test", "country": "SA",
              "city": "الرياض", "target_count": 10},
        timeout=20,
    )
    assert scrape.status_code == 200, scrape.text
    time.sleep(7)  # العامل الخلفي + الحفظ الدوري كل 5 ثوانٍ

    f_tasks, f_leads = farm(base)
    snap = {
        "accounts": a0,
        "rotations": rotations(base),
        "farm_tasks": f_tasks,
        "farm_leads": f_leads,
        "scraping_tasks": scraping(base),
    }
    SNAP.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    print("BEFORE RESTART:", json.dumps(snap, ensure_ascii=False))


def after(base: str) -> None:
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    f_tasks, f_leads = farm(base)
    now = {
        "accounts": accounts(base),
        "rotations": rotations(base),
        "farm_tasks": f_tasks,
        "farm_leads": f_leads,
        "scraping_tasks": scraping(base),
    }
    print("AFTER RESTART: ", json.dumps(now, ensure_ascii=False))
    lost = [k for k, v in snap.items() if now.get(k) != v]
    if lost:
        print("FAILED (state lost):", lost)
        raise SystemExit(1)
    print("PERSISTENCE VERIFIED: state survived a real restart")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=("before", "after"))
    ap.add_argument("--base", default="http://127.0.0.1", help="مضيف الخدمات")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    if args.phase == "before":
        before(args.base.rstrip("/"))
    else:
        after(args.base.rstrip("/"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
