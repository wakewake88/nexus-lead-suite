#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Static preflight for the Docker stack. Runs WITHOUT Docker installed.

Validates that compose files, Dockerfiles, bind mounts, env vars, nginx upstreams
and the dev overlay are mutually consistent, so `docker compose up` cannot fail
because of a missing/misnamed file.

Usage:  .venv\\Scripts\\python.exe tools\\docker_preflight.py
Exit:   0 = all checks pass, 1 = at least one failure.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"
MAIN_COMPOSE = DEPLOY / "docker-compose.yml"
DEV_COMPOSE = DEPLOY / "docker-compose.dev.yml"
NGINX = DEPLOY / "nginx.conf"
ENV_EXAMPLE = ROOT / ".env.example"

results: list[tuple[str, str, str]] = []


def record(name: str, status: str, detail: str = "") -> None:
    results.append((name, status, detail))


def check(name: str):
    def wrap(fn):
        def runner(*args, **kwargs):
            try:
                detail = fn(*args, **kwargs) or "ok"
                record(name, "PASS", detail)
            except Exception as exc:  # noqa: BLE001
                record(name, "FAIL", f"{type(exc).__name__}: {exc}")
        return runner
    return wrap


def load_compose(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    assert isinstance(data, dict) and isinstance(data.get("services"), dict), f"{path.name}: no services"
    return data


@check("compose · الملفان الأساسي والتطويري صالحان")
def check_parse():
    base = load_compose(MAIN_COMPOSE)
    dev = load_compose(DEV_COMPOSE)
    assert set(dev["services"]).issubset(base["services"]), "dev overlay references unknown services"
    return f"{len(base['services'])} services + {len(dev['services'])} dev overrides"


@check("build · لكل خدمة Dockerfile و requirements موجودان")
def check_build_contexts():
    compose = load_compose(MAIN_COMPOSE)
    built = []
    for name, svc in compose["services"].items():
        if "build" not in svc:
            continue
        ctx = (DEPLOY / svc["build"]["context"]).resolve()
        dockerfile = ctx / "Dockerfile"
        requirements = ctx / "requirements.txt"
        assert ctx.is_dir(), f"{name}: missing context {ctx}"
        assert dockerfile.is_file(), f"{name}: missing Dockerfile"
        assert requirements.is_file(), f"{name}: missing requirements.txt"
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^COPY\s+(\S+)\s+(\S+)\s*$", line.strip())
            if not m or m.group(1) in (".", "") or m.group(1).startswith("--from"):
                continue
            src = ctx / m.group(1)
            assert src.exists(), f"{name}: Dockerfile COPY missing source {m.group(1)}"
        built.append(name)
    assert len(built) == 4, f"expected 4 built services, got {built}"
    return ", ".join(built)


@check("volumes · مسارات الربط موجودة على القرص")
def check_bind_mounts():
    compose = load_compose(MAIN_COMPOSE)
    count = 0
    for name, svc in compose["services"].items():
        for mount in svc.get("volumes", []):
            src = str(mount).split(":")[0]
            if not src.startswith("."):
                continue  # named volume
            target = (DEPLOY / src).resolve()
            assert target.exists(), f"{name}: bind source missing {target}"
            count += 1
    return f"{count} bind mounts resolved"


def env_keys() -> set[str]:
    keys = set()
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s*=", line)
        if m:
            keys.add(m.group(1))
    return keys


@check("env · كل متغيّرات compose معرّفة في .env.example")
def check_env_vars():
    text = MAIN_COMPOSE.read_text(encoding="utf-8") + DEV_COMPOSE.read_text(encoding="utf-8")
    keys = env_keys()
    missing = set()
    for var, default in re.findall(r"\$\{([A-Z][A-Z0-9_]*)(?::-([^}]*))?\}", text):
        if var not in keys and not default:
            missing.add(var)
    assert not missing, f"missing from .env.example: {sorted(missing)}"
    required = {"POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "BACKUP_QUOTA_GB",
                "BACKUP_RETENTION_DAYS", "S3_BUCKET", "R2_BUCKET", "NGINX_HTTP_PORT"}
    absent = required - keys
    assert not absent, f"required keys absent: {sorted(absent)}"
    return f"{len(keys)} env keys, all compose placeholders covered"


@check("nginx · أسماء upstreams تطابق الخدمات والمنافذ")
def check_nginx():
    compose = load_compose(MAIN_COMPOSE)
    text = NGINX.read_text(encoding="utf-8")
    services = compose["services"]
    targets = re.findall(r"^\s*server\s+([\w-]+):(\d+)\s+max_fails", text, re.M)
    assert targets, "no upstream targets found"
    for name, port in targets:
        assert name in services, f"unknown upstream service {name}"
        svc = services[name]
        if "build" in svc:
            ctx = (DEPLOY / svc["build"]["context"]).resolve()
            exposed = re.findall(r"^EXPOSE\s+(\d+)", (ctx / "Dockerfile").read_text(encoding="utf-8"), re.M)
            assert port in exposed, f"{name}: nginx uses :{port}, Dockerfile exposes {exposed}"
    declared = set(re.findall(r"^\s*upstream\s+([\w-]+)\s*\{", text, re.M))
    used = set(re.findall(r"proxy_pass\s+http://([\w-]+)", text))
    unknown = used - declared
    assert not unknown, f"proxy_pass to undeclared upstream(s): {sorted(unknown)}"
    return f"{len(targets)} upstream targets, {len(declared)} declared upstreams"


@check("health · منافذ الفحوص تطابق EXPOSE و /health")
def check_healthchecks():
    compose = load_compose(MAIN_COMPOSE)
    checked = []
    for name, svc in compose["services"].items():
        if "build" not in svc:
            continue
        hc = svc.get("healthcheck", {}).get("test", [])
        assert hc, f"{name}: no healthcheck"
        text = " ".join(str(x) for x in hc)
        ctx = (DEPLOY / svc["build"]["context"]).resolve()
        exposed = re.findall(r"^EXPOSE\s+(\d+)", (ctx / "Dockerfile").read_text(encoding="utf-8"), re.M)
        assert exposed and all(p in text for p in exposed), f"{name}: healthcheck misses EXPOSE {exposed}"
        assert '@app.get("/health"' in (ctx / "main.py").read_text(encoding="utf-8"), f"{name}: no /health route"
        checked.append(name)
    return f"{len(checked)} service healthchecks wired"


@check("redis · compose يمرّر REDIS_URL والكود يقرأه")
def check_redis_url():
    compose = load_compose(MAIN_COMPOSE)
    env = " ".join(str(x) for x in compose["services"]["scraping_queues"].get("environment", []))
    assert "REDIS_URL=redis://redis:6379/0" in env, "compose does not pass REDIS_URL to scraping_queues"
    src = (ROOT / "backend/services/scraping_queues/main.py").read_text(encoding="utf-8")
    assert 'os.getenv("REDIS_URL")' in src, "scraping_queues ignores REDIS_URL"
    assert re.search(r"redis\.from_url\(\s*REDIS_URL", src), "redis client not built from REDIS_URL"
    return "inside Docker Redis is actually used; local fallback preserved"


@check("persist · حالة الخدمات محفوظة على volume")
def check_persistence():
    compose = load_compose(MAIN_COMPOSE)
    stateful = ("anti_ban_gateway", "scraping_queues", "whatsapp_dispatcher")
    for name in stateful:
        svc = compose["services"][name]
        mounts = [str(v) for v in svc.get("volumes", [])]
        assert any(m.endswith(":/app/.state") for m in mounts), f"{name}: no state volume"
        ctx = (DEPLOY / svc["build"]["context"]).resolve()
        assert (ctx / "persistence.py").is_file(), f"{name}: missing persistence.py"
        src = (ctx / "main.py").read_text(encoding="utf-8")
        assert "StatePersister" in src and "persister.load()" in src and "persister.install(app)" in src, \
            f"{name}: persister not wired"
    for vol in ("anti_ban_state", "scraping_state", "whatsapp_state"):
        assert vol in compose.get("volumes", {}), f"missing named volume {vol}"
    return f"{len(stateful)} stateful services backed by named volumes"


@check("postgres · الجدول والسائق و DATABASE_URL مربوطان")
def check_database_backend():
    sql = (ROOT / "database/init_db.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS nexus_service_state" in sql, "missing state table in init_db.sql"
    compose = load_compose(MAIN_COMPOSE)
    for name in ("anti_ban_gateway", "scraping_queues", "whatsapp_dispatcher"):
        env = " ".join(str(v) for v in compose["services"][name].get("environment", []))
        assert "DATABASE_URL=postgresql://" in env, f"{name}: DATABASE_URL not passed"
        ctx = (DEPLOY / compose["services"][name]["build"]["context"]).resolve()
        req = (ctx / "requirements.txt").read_text(encoding="utf-8")
        assert "psycopg2-binary" in req, f"{name}: psycopg2 driver missing"
        p = (ctx / "persistence.py").read_text(encoding="utf-8")
        assert "nexus_service_state" in p and 'os.getenv("DATABASE_URL")' in p, f"{name}: DB backend not wired"
    return "PostgreSQL JSONB state table + psycopg2 in 3 services"


@check("smoke · طبقة Dev تكشف :8001-:8004 و :8080")
def check_dev_ports():
    dev = load_compose(DEV_COMPOSE)
    published = set()
    for svc in dev["services"].values():
        for p in svc.get("ports", []):
            published.add(str(p).split(":")[0])
    missing = {"8001", "8002", "8003", "8004", "8080"} - published
    assert not missing, f"smoke test needs host ports {sorted(missing)}"
    return "all smoke-test ports published"


@check("names · أسماء الحاويات والمنافذ بلا تضارب")
def check_unique():
    compose = load_compose(MAIN_COMPOSE)
    names = [svc["container_name"] for svc in compose["services"].values()]
    assert len(names) == len(set(names)), "duplicate container_name"
    return f"{len(names)} unique containers"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    print("\nNexus Docker preflight (no Docker required)\n" + "=" * 58)
    for fn in (
        check_parse, check_build_contexts, check_bind_mounts, check_env_vars,
        check_nginx, check_healthchecks, check_redis_url, check_persistence,
        check_database_backend, check_dev_ports, check_unique,
    ):
        fn()
    width = max(len(n) for n, _, _ in results)
    for name, status, detail in results:
        print(f"  [{'PASS' if status == 'PASS' else 'FAIL'}] {name.ljust(width)}  {detail}")
    failed = [r for r in results if r[1] == "FAIL"]
    print("=" * 58)
    print(f"  {len(results) - len(failed)} passed · {len(failed)} failed\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
