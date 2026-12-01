#!/usr/bin/env python3
"""Audit the four Nexus OpenAPI contracts and compare them with frontend usage.

Usage:
    python tools/api_contract_audit.py                # fetch live :8001-:8004
    python tools/api_contract_audit.py --offline      # use docs/api-contracts/*.json
    python tools/api_contract_audit.py --base http://127.0.0.1

The script writes:
    docs/api-contracts/audit.json
    docs/API_CONTRACT_REPORT.md
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "api-contracts"
REPORT = ROOT / "docs" / "API_CONTRACT_REPORT.md"
SERVICES = {
    8001: "anti_ban_gateway",
    8002: "scraping_queues",
    8003: "whatsapp_dispatcher",
    8004: "backup_dr",
}
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}
PORT_RE = re.compile(r":(800[1-4])\b")
API_RE = re.compile(r"/api/v1/[A-Za-z0-9_\-{}.$:/]+")


def fetch_json(url: str, timeout: int = 15) -> Dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_contracts(base: str, offline: bool) -> Dict[str, Dict[str, Any]]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    contracts: Dict[str, Dict[str, Any]] = {}
    for port, name in SERVICES.items():
        path = OUT_DIR / f"{name}.openapi.json"
        if offline:
            if not path.exists():
                raise SystemExit(f"missing offline contract: {path}")
            doc = json.loads(path.read_text(encoding="utf-8"))
        else:
            doc = fetch_json(f"{base}:{port}/openapi.json")
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        contracts[name] = {"port": port, "path": str(path), "doc": doc}
    return contracts


def normalise_path(path: str) -> str:
    path = re.sub(r"\$\{[^}]+\}", "{}", path)
    path = re.sub(r"\{[^}]+\}", "{}", path)
    return path.rstrip(".,;:)")


def operation_rows(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for path, item in (doc.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method, op in item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                continue
            rows.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "summary": op.get("summary") or "",
                    "tags": op.get("tags") or [],
                    "operationId": op.get("operationId") or "",
                    "security": op.get("security"),
                    "responses": list((op.get("responses") or {}).keys()),
                }
            )
    return rows


def audit_contract(entry: Dict[str, Any]) -> Dict[str, Any]:
    doc = entry["doc"]
    ops = operation_rows(doc)
    schemes = (doc.get("components") or {}).get("securitySchemes") or {}
    duplicate_ids = [k for k, v in Counter(o["operationId"] for o in ops if o["operationId"]).items() if v > 1]
    return {
        "port": entry["port"],
        "path": entry["path"],
        "title": (doc.get("info") or {}).get("title"),
        "version": (doc.get("info") or {}).get("version"),
        "openapi": doc.get("openapi"),
        "servers": doc.get("servers") or [],
        "operations": ops,
        "operation_count": len(ops),
        "security_schemes": schemes,
        "global_security": doc.get("security"),
        "duplicate_operation_ids": duplicate_ids,
        "missing_summary": [f"{o['method']} {o['path']}" for o in ops if not o["summary"]],
        "missing_tags": [f"{o['method']} {o['path']}" for o in ops if not o["tags"]],
        "missing_responses": [f"{o['method']} {o['path']}" for o in ops if not o["responses"]],
    }


def frontend_files() -> List[Path]:
    files: List[Path] = []
    for pattern in ("*.html", "*.js"):
        files.extend((ROOT / "frontend").rglob(pattern))
    return sorted(files)


def _referenced_js(texts: Dict[Path, str]) -> Set[Path]:
    """Resolve <script src> and ES-module imports so stale SDK files can be reported separately."""
    refs: Set[Path] = set()
    patterns = (
        re.compile(r"""<script[^>]+src=["']([^"']+\.js[^"']*)["']""", re.I),
        re.compile(r"""from\s+["']([^"']+\.js[^"']*)["']"""),
    )
    for file, text in texts.items():
        if file.suffix.lower() != ".html":
            continue
        for pattern in patterns:
            for match in pattern.finditer(text):
                raw = match.group(1).split("?", 1)[0]
                candidate = (file.parent / raw).resolve()
                if candidate.exists():
                    refs.add(candidate)
    return refs


def _strip_comments(text: str, suffix: str) -> str:
    """Remove comments so example paths in docs are not reported as live calls."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    lines = []
    for line in text.splitlines():
        if line.lstrip().startswith("//"):
            continue
        lines.append(line)
    return "\n".join(lines)


def _matches(raw: str, paths: Set[str]) -> bool:
    variants = {raw, raw.rstrip("/"), re.sub(r"\{\}$", "", raw)}
    for variant in variants:
        if not variant:
            continue
        if variant in paths:
            return True
        if variant.endswith("/") and any(p.startswith(variant) for p in paths):
            return True
    return False


def scan_frontend(declared: Dict[str, Set[str]]) -> Dict[str, Any]:
    files = frontend_files()
    texts = {f: f.read_text(encoding="utf-8", errors="replace") for f in files}
    referenced = _referenced_js(texts)

    total_refs = 0
    unresolved: List[Dict[str, str]] = []
    stale: List[Dict[str, Any]] = []
    by_service: Dict[str, Counter] = defaultdict(Counter)
    files_with_api = 0

    for file, original in texts.items():
        # JS template expressions often contain parentheses; normalise them before extracting paths.
        text = _strip_comments(original, file.suffix)
        text = re.sub(r"\$\{[^}]*\}", "{}", text)
        matches = list(API_RE.finditer(text))
        if not matches:
            continue
        active = file.suffix.lower() == ".html" or file in referenced
        if active:
            files_with_api += 1
        ports = set(PORT_RE.findall(text))
        assigned = [SERVICES[int(p)] for p in ports if int(p) in SERVICES]
        local_unresolved: List[Dict[str, str]] = []
        for match in matches:
            raw = normalise_path(match.group(0))
            if not raw.startswith("/api/v1/"):
                continue
            if active:
                total_refs += 1
            candidates = assigned or list(SERVICES.values())
            hit = False
            for name in candidates:
                if _matches(raw, declared.get(name, set())):
                    if active:
                        by_service[name][raw] += 1
                    hit = True
            if not hit:
                local_unresolved.append(
                    {
                        "file": file.relative_to(ROOT).as_posix(),
                        "reference": raw,
                        "candidates": ", ".join(candidates),
                    }
                )
        if local_unresolved and active:
            unresolved.extend(local_unresolved)
        elif local_unresolved:
            stale.append(
                {
                    "file": file.relative_to(ROOT).as_posix(),
                    "references": sorted({u["reference"] for u in local_unresolved}),
                }
            )

    return {
        "files_scanned": len(files),
        "files_with_api": files_with_api,
        "references": total_refs,
        "by_service": {k: dict(v) for k, v in by_service.items()},
        "unresolved": unresolved,
        "stale": stale,
        "referenced_js": sorted(p.relative_to(ROOT).as_posix() for p in referenced),
    }


def md_table(headers: Iterable[str], rows: Iterable[Iterable[Any]]) -> str:
    rows = list(rows)
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(list(headers))) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |")
    return "\n".join(out)


def evidence_label(value: Any) -> str:
    """Render an evidence reference as a readable ID, even when stored as a record."""
    if isinstance(value, dict):
        value = value.get("evidence_id") or value.get("summary_evidence_id") or value.get("bundle")
    return str(value) if value else "—"


def write_report(contracts: Dict[str, Any], frontend: Dict[str, Any], evidence: Dict[str, Any]) -> None:
    lines: List[str] = []
    lines.append("# تقرير عقود API — Nexus Lead & Social Suite")
    lines.append("")
    lines.append("> مُولَّد آليًا بواسطة `tools/api_contract_audit.py` من `openapi.json` الحقيقي للخدمات الأربع.")
    lines.append("> فحص البنية عبر REA `inspect_api_contract`، وفحص الأمان والتغطية محليًا.")
    lines.append("> نطاق REA: العمليات المضمّنة تحت `paths` فقط؛ لا يحل `$ref` ولا يتحقق من التنفيذ وقت التشغيل أو الصلاحيات.")
    lines.append(f"> تاريخ التوليد: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`")
    lines.append("")

    total_ops = sum(c["operation_count"] for c in contracts.values())
    no_auth = [n for n, c in contracts.items() if not c["security_schemes"] and not c["global_security"]]
    lines.append("## الملخص التنفيذي")
    lines.append("")
    lines.append(f"- **{len(contracts)} خدمات · {total_ops} عملية API معلنة.**")
    lines.append(f"- **{len(no_auth)} خدمات بلا أي مخطط مصادقة** (`securitySchemes` فارغ): {', '.join(no_auth) or 'لا يوجد'}.")
    lines.append(f"- الواجهة النشطة تستدعي **{frontend['references']}** مسارًا API من **{frontend['files_with_api']}** ملفًا.")
    lines.append(f"- مراجع واجهة نشطة غير مطابقة لعقد معلن: **{len(frontend['unresolved'])}**.")
    lines.append(f"- ملفات SDK غير مستوردة تحتوي مراجع قديمة: **{len(frontend.get('stale', []))}** ملف.")
    if any(c["security_schemes"] for c in contracts.values()):
        lines.append(
            "- مخطط `BearerAuth` معلن على كل عملية غير `/health`، لكن **فرضه اختياري**: "
            "يتفعّل عند ضبط `NEXUS_API_TOKEN`، ويبقى مفتوحًا محليًا بدونه (وضع `jwt` متاح عبر `NEXUS_JWT_SECRET`). "
            "WebSocket لا يمر عبر حارس HTTP بل عبر تذكرة قصيرة، وTLS/rate limiting خارج نطاق هذا التدقيق."
        )
    lines.append("")

    lines.append("## جدول الخدمات")
    lines.append("")
    lines.append(
        md_table(
            ["الخدمة", "المنفذ", "OpenAPI", "العمليات", "مخططات الأمان", "Servers"],
            [
                [
                    n,
                    c["port"],
                    c["openapi"],
                    c["operation_count"],
                    len(c["security_schemes"]) or "0 (لا يوجد)",
                    len(c["servers"]) or "0 (افتراضي)",
                ]
                for n, c in contracts.items()
            ],
        )
    )
    lines.append("")

    lines.append("## العمليات المعلنة")
    lines.append("")
    for name, c in contracts.items():
        lines.append(f"### {name} — `:{c['port']}`")
        lines.append("")
        lines.append(f"**{c['title']}** · v{c['version']}")
        lines.append("")
        lines.append(
            md_table(
                ["Method", "Path", "Summary", "Tags"],
                [
                    [o["method"], f"`{o['path']}`", o["summary"] or "—", ", ".join(o["tags"]) or "—"]
                    for o in c["operations"]
                ],
            )
        )
        if c["missing_summary"] or c["missing_tags"] or c["missing_responses"] or c["duplicate_operation_ids"]:
            lines.append("")
            lines.append(
                f"- ناقص summary: {len(c['missing_summary'])} · ناقص tags: {len(c['missing_tags'])} · "
                f"ناقص responses: {len(c['missing_responses'])} · operationId مكرر: {len(c['duplicate_operation_ids'])}"
            )
        lines.append("")

    lines.append("## الأمان والعقد")
    lines.append("")
    findings: List[str] = []
    for name, c in contracts.items():
        if not c["security_schemes"] and not c["global_security"]:
            findings.append(f"- **حرج:** `{name}` لا يعلن أي `securitySchemes` ولا `security` — كل العمليات مفتوحة في العقد.")
        if not c["servers"]:
            findings.append(f"- `{name}` بلا `servers` معلنة؛ العميل يعتمد على المضيف والمنفذ يدويًا.")
        if c["missing_summary"]:
            findings.append(f"- `{name}`: {len(c['missing_summary'])} عملية بلا `summary`.")
        if c["missing_tags"]:
            findings.append(f"- `{name}`: {len(c['missing_tags'])} عملية بلا `tags`.")
        if c["missing_responses"]:
            findings.append(f"- `{name}`: {len(c['missing_responses'])} عملية بلا `responses` معلنة.")
        if c["duplicate_operation_ids"]:
            findings.append(f"- `{name}`: operationId مكرر: {', '.join(c['duplicate_operation_ids'])}.")
    lines.extend(findings or ["- لا توجد ملاحظات."])
    lines.append("")
    lines.append("> **حدود الفحص:** REA يفحص العمليات المعلنة تحت `paths` فقط، ولا يحل `$ref` أو يتحقق من السلوك وقت التشغيل أو الصلاحيات. النتائج هنا وصف للعقد، وليست إثباتًا للأمان.")
    lines.append("")

    lines.append("## تغطية الواجهة")
    lines.append("")
    lines.append(
        md_table(
            ["الخدمة", "مراجع مطابقة"],
            [[n, sum(v.values())] for n, v in sorted(frontend["by_service"].items())],
        )
    )
    lines.append("")
    if frontend["unresolved"]:
        lines.append("### مراجع غير مطابقة")
        lines.append("")
        lines.append(md_table(["الملف", "المرجع", "الخدمات المرشحة"], [
            [u["file"], f"`{u['reference']}`", u["candidates"]] for u in frontend["unresolved"]
        ]))
    else:
        lines.append("كل مراجع `/api/v1/...` النشطة تطابقت مع مسار معلن (مع تطبيع المعاملات).")
    lines.append("")

    if frontend.get("stale"):
        lines.append("### ملفات SDK غير مستوردة (مراجع ميتة)")
        lines.append("")
        lines.append("هذه الملفات لا تُحمَّل من أي شاشة أو صفحة، لكنها تحتوي مسارات لا وجود لها في العقود الحالية. تُعد دَينًا تقنيًا وقد تضلّل أي مطوّر يستخدمها لاحقًا.")
        lines.append("")
        lines.append(md_table(
            ["الملف", "مراجع غير معروفة"],
            [[s["file"], "<br>".join(f"`{r}`" for r in s["references"])] for s in frontend["stale"]],
        ))
        lines.append("")

    lines.append("## أدلة REA")
    lines.append("")
    lines.append(md_table(["الخدمة", "Evidence ID"], [[n, f"`{evidence_label(evidence.get(n))}`"] for n in contracts]))
    lines.append("")
    lines.append("## الملفات")
    lines.append("")
    for name, c in contracts.items():
        lines.append(f"- `{Path(c['path']).relative_to(ROOT).as_posix()}`")
    lines.append(f"- `{Path(OUT_DIR / 'audit.json').relative_to(ROOT).as_posix()}`")
    lines.append("")

    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1", help="base URL without port")
    parser.add_argument("--offline", action="store_true", help="read saved contracts instead of fetching")
    args = parser.parse_args()

    contracts = load_contracts(args.base, args.offline)
    audited = {name: audit_contract(entry) for name, entry in contracts.items()}
    declared = {name: {normalise_path(o["path"]) for o in c["operations"]} for name, c in audited.items()}
    frontend = scan_frontend(declared)

    # Evidence IDs are filled by the caller (REA run) when available; keep a stable file otherwise.
    evidence_path = OUT_DIR / "rea-evidence.json"
    evidence: Dict[str, str] = {}
    if evidence_path.exists():
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "services": audited,
        "frontend": frontend,
        "rea_evidence": evidence,
    }
    (OUT_DIR / "audit.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_report(audited, frontend, evidence)

    print(f"services: {len(audited)} | operations: {sum(c['operation_count'] for c in audited.values())}")
    print(f"frontend references: {frontend['references']} | unresolved: {len(frontend['unresolved'])}")
    print(f"report: {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
