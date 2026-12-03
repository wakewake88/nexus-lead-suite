# Nexus Lead & Social Suite

Enterprise Social Automation, B2B Lead Scraping & Cyber Sentinel Hub.
منصة أتمتة تسويق وسحب بيانات B2B مع مركز عمليات سيبراني (Nexus Sentinel AI).

- **الواجهة:** Tailwind CSS + Vanilla JS + Lucide Icons — RTL عربي — ثيم داكن `#0B0F19`
- **الباك إند:** Python 3.11 / FastAPI — 4 خدمات مصغّرة (`:8001`–`:8004`)
- **البنية:** PostgreSQL 16 + Redis 7 + Nginx + Docker Compose

---

## التشغيل السريع

### 1) تشغيل كل شيء محلياً (بدون Docker) — الأسهل

```powershell
.\run-local.ps1
```

يشغّل الخدمات الأربع + **بوابة محلية نفس الأصل** على `:8080` كعمليات مستقلة (تعيش بعد إغلاق النافذة).
البوابة تقدّم `frontend/` وتُوكّل `/api/*` و`/ws/*` إلى `:8001`–`:8004`، فتعمل الشاشات
بنفس المسارات التي تستخدمها خلف Nginx بلا عناوين مطلقة. يتخطى أي خدمة تعمل بالفعل،
وينتظر جاهزيتها عبر `/health` قبل أن يطبع الروابط.

```powershell
.\run-local.ps1 -Restart     # إيقاف ثم تشغيل نظيف
.\run-local.ps1 -NoInstall   # تخطي pip
.\stop-local.ps1             # إيقاف كل الخدمات
```

- **فهرس الشاشات:** <http://127.0.0.1:8080/screens/index.html>
- **لوحة الحالة الحية:** <http://127.0.0.1:8080/screens/live.html>
- **Swagger:** `:8001/docs` · `:8002/docs` · `:8003/docs` · `:8004/docs`
- **السجلات:** `logs\8001.out` · `logs\8002.err` …

> بعد أي إعادة تشغيل للجهاز، شغّل `.\run-local.ps1` ثم تحقّق بـ `tools\smoke_test.py`.

### 2) معاينة الشاشات فقط

```bash
cd frontend
python -m http.server 8080
```

ثم افتح <http://localhost:8080/screens/index.html>.

> هذه معاينة **ثابتة فقط** بلا API؛ للربط الحقيقي استخدم `.\run-local.ps1` أو Docker.
> الخدمات تعمل بدون Redis في وضع in-memory (للتطوير فقط).

### 3) البيئة الكاملة (Docker)

> الحزمة شُغّلت فعليًا على Docker Desktop 29.9.3: جميع الحاويات بصحة جيدة (`healthy`)،
> وفحص `tools/smoke_test.py` نجح **15/15** عبر المنافذ المنشورة.
> الفحص الثابت `tools/docker_preflight.py` لا يزال متاحًا (11/11) ولا يحتاج Docker.

**ويندوز — الأسهل:**

```powershell
.\deploy\run-docker.ps1          # يبني .env ويشغّل الحاويات وينتظر /health
.\deploy\run-docker.ps1 -Dev     # ينشر :8001-:8004 و:8080 ثم شغّل smoke_test تلقائياً
.\deploy\run-docker.ps1 -Down    # إيقاف (أضف -Purge لحذف volumes)
```

> **مهم:** قبل التشغيل بـ `-Dev`، أوقف الخدمات المحلية القديمة حتى لا تتصادم مع المنافذ
> المنشورة: `.\stop-local.ps1`. ولعرض السجلات من جذر المشروع استخدم نفس أعلام الملفات:
>
> ```powershell
> docker compose --env-file .env -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml logs --tail=100 backup_dr
> docker compose --env-file .env -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml ps -a
> ```
>
> دون `-f ...` سيقول Docker `no configuration file provided` لأن الملف داخل `deploy\`.

**أي منصة (أوامر مباشرة):**

```bash
cp .env.example .env
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
```

ثم افتح <http://localhost/> (أو المنفذ من `NGINX_HTTP_PORT`).

### TLS محلي (شهادة ذاتية التوقيع)

```powershell
python tools\gen_dev_cert.py                       # deploy/certs/nexus.crt|key (لا تُرفع للـ Git)
docker compose --env-file .env -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml up -d --build   # HTTPS على :8443
curl -k https://127.0.0.1:8443/health
```

الشهادة تغطي `localhost` و`127.0.0.1` فقط، وهي **للتطوير المحلي**. رأس `Strict-Transport-Security`
يُضاف على HTTPS فقط، ولا يُضاف على HTTP.

للتحقق من الحزمة كاملة عبر البوابة، أضف طبقة التطوير ثم شغّل الفحص:

```bash
docker compose --env-file .env -f deploy/docker-compose.yml \
  -f deploy/docker-compose.dev.yml up -d --build
python tools/smoke_test.py        # 15 فحصاً عبر :8001-:8004 و:8080
python tools/docker_preflight.py  # فحص ثابت لا يحتاج Docker (11/11)
```

`deploy/deploy.sh` قديم (يولّد بنية خدمات مختلفة عن البنية الحالية)؛ **لا تستخدمه**.
المرجع هو `deploy/docker-compose.yml` + `deploy/run-docker.ps1`.

### بقاء الحالة بعد إعادة التشغيل

الحسابات/العُقد/الأحداث والمهام والليدز تُحفظ الآن في ملف JSON صغير
(`<service>/.state/state.json`) بعد كل طلب تعديل، ودوريًا كل 5 ثوانٍ للعاملات الخلفية.
داخل Docker تُثبّت على volumes `anti_ban_state` / `scraping_state` / `whatsapp_state`،
بالتالي لا تضيع الحالة عند إعادة إنشاء الحاوية. النسخ الاحتياطي على `backup_data`.

تحقق حقيقي من ذلك:

```powershell
python tools\persistence_check.py before
.\run-local.ps1                    # أو: docker compose ... restart
python tools\persistence_check.py after
```

### PostgreSQL كمصدر للحالة

الخدمات الثلاث تقرأ `DATABASE_URL` عند الإقلاع: إن كانت قابلة للاتصال تُحفظ اللقطات في
الجدول `nexus_service_state` كـ `JSONB` حقيقي (مُعرَّف في `database/init_db.sql`)،
وإن غاب Postgres تعود تلقائيًا إلى ملف JSON المحلي — نفس السلوك السابق بلا انقطاع.
نوع المصدر ظاهر في `/health` تحت `state_backend`: `postgres` أو `json`.

داخل Docker لا تحتاج أي إعداد إضافي: `DATABASE_URL` يُمرَّر تلقائيًا من Compose.
محليًا يمكنك استخدام PostgreSQL محمول بلا صلاحيات admin:

```powershell
.\tools\local_postgres.ps1 -PgBin C:\path\to\pgsql\bin -Action start
.\run-local.ps1 -DatabaseUrl "postgresql://postgres@127.0.0.1:55432/nexus_lead_suite"
```

اترك `S3_BUCKET`/`R2_BUCKET` فارغين إن لم يكن لديك تخزين سحابي حقيقي.

---

## هيكل المشروع

```
nexus-lead-suite/
├── .github/workflows/ci-cd.yml      # CI/CD + اختبارات + نسخ احتياطي
├── backend/
│   ├── services/
│   │   ├── anti_ban_gateway/        # إدارة البروكسيات والبصمات + 2FA   :8001
│   │   ├── scraping_queues/         # طوابير السحب B2B (Celery/Redis)   :8002
│   │   ├── whatsapp_dispatcher/     # حملات الواتساب + WebSocket         :8003
│   │   └── backup_dr/               # نسخ احتياطي حقيقي + DR Sandbox    :8004
│   └── tests/test_integration_suite.py
├── database/init_db.sql             # سكيما PostgreSQL الكاملة
├── deploy/
│   ├── docker-compose.yml
│   ├── nginx.conf                   # Reverse proxy + WebSocket upgrade
│   ├── deploy.sh
│   ├── restore_db.sh
│   ├── backup_daily_cron.sh
│   ├── cloud_backup_sync.sh         # S3 / R2
│   └── dr_drill_sandbox.sh          # تدريب استرجاع الكوارث
├── docs/screens/                    # صور Stitch الأصلية لكل شاشة
├── docs/preview/                    # لقطات من التشغيل الفعلي بعد الربط (shot-*.png)
├── frontend/
│   ├── index.html                   # تحويل إلى screens/index.html
│   ├── client-sdk/
│   │   ├── nexus-api.js             # عميل موحّد للخدمات الأربع (المستخدم فعليًا)
│   │   ├── auth.js                  # الرمز/الدخول/تذاكر WS + تغليف fetch/WebSocket
│   │   ├── live-badge.js            # شارة الحالة + ربط data-live في كل الشاشات
│   │   └── websocket_client.js      # عميل البث اللحظي مع reconnect
│   └── screens/
│       ├── index.html               # فهرس الشاشات
│       ├── live.html                # لوحة الحالة الحية (متصلة بالـ API)
│       └── 01_dashboard.html … 13_cloud_backup_dr.html
├── .env.example
├── run-local.ps1                    # تشغيل الخدمات كعمليات مستقلة + انتظار /health
├── stop-local.ps1                   # إيقاف كل الخدمات
├── tools/
│   ├── smoke_test.py                # فحص صحة شامل (15 فحصًا) — صالح لـ CI
│   ├── security_selftest.py         # مصفوفة المصادقة/RBAC/WS/429/CORS
│   ├── integration_selftest.py      # محولات Meta/Google/Twilio بخادم اختبار محلي
│   ├── local_gateway.py             # بوابة same-origin لـ run-local.ps1
│   ├── install_security_modules.py  # توزيع وحدات الأمان والتكامل على الخدمات
│   ├── patch_nginx.py               # حدود الحافة + HSTS + TLS
│   ├── build_origin_config.py       # توليد nginx-origin.conf لـ Cloudflare
│   ├── fetch_cloudflare_ips.py      # جلب نطاقات Cloudflare للجدار
│   ├── gen_dev_cert.py              # شهادة محلية ذاتية التوقيع
│   ├── unify_frontend_origin.py     # توحيد أصل الشاشات وحقن auth.js
│   └── build_project.py             # مولّد المشروع من تصدير Stitch
└── README.md
```

---

## الشاشات

| # | الملف | الشاشة |
|---|-------|--------|
| 01 | `01_dashboard.html` | لوحة التحكم المركزية |
| 02 | `02_social_tools.html` | أدوات السوشيال والاستخراج |
| 03 | `03_b2b_engine.html` | محرك بيانات الشركات B2B |
| 04 | `04_farm_automation.html` | الأتمتة ومزرعة التفاعل |
| 05 | `05_whatsapp_center.html` | مركز حملات الواتساب |
| 06 | `06_chrome_studio.html` | استوديو إضافات كروم |
| 07 | `07_accounts_firewall.html` | الحسابات والبروكسي وجدار الحماية |
| 08 | `08_competitors_ads.html` | استخراج وتحليل المنافسين |
| 09 | `09_task_engine.html` | مركز إدارة وتتبع المهام |
| 10 | `10_sentinel_radar.html` | لوحة الرادار السيبراني |
| 11 | `11_fingerprint_hub.html` | محلل البصمات والبيئات |
| 12 | `12_threat_stream.html` | سجل الأحداث الأمنية |
| 13 | `13_cloud_backup_dr.html` | النسخ الاحتياطي والتعافي من الكوارث |

**إضافية (كلها مربوطة):** `_extras/social_platforms_queue.html` · `_extras/whatsapp_center_alt.html` · `_extras/live_campaign_monitor.html` · `_extras/marketing_automation_suite.html`

> الفهرس الكامل: `frontend/screens/index.html` — **17/17 شاشة مربوطة بالـ API**، بلا أرقام تصميمية غير مرتبطة.

---

## المنافذ والـ Endpoints

| الخدمة | العنوان |
|--------|---------|
| الواجهة الأمامية | `http://localhost/` (أو `:8080` محليًا) |
| بوابة API | `http://localhost/api/v1/` |
| HTTPS محلي | `https://localhost:8443/` — شهادة ذاتية التوقيع |
| WebSocket | `ws(s)://localhost/ws/v1/live-feed` · `/ws/v1/security-events` |
| PostgreSQL | `localhost:5432` — قاعدة `nexus_lead_suite` |
| Redis | `localhost:6379` |
| anti_ban_gateway | `http://localhost:8001/` |
| scraping_queues | `http://localhost:8002/` |
| whatsapp_dispatcher | `http://localhost:8003/` |
| backup_dr | `http://localhost:8004/` |

**أهم المسارات الحقيقية:**

| المسار | الوصف |
|---|---|
| `GET :8001/api/v1/security/proxies/status` | صحة عُقد البروكسي وزمن الاستجابة |
| `GET :8001/api/v1/security/events?limit=50` | **سجل الأحداث الأمنية الحقيقية + إحصاءاتها** |
| `WS :8001/ws/v1/security-events` | بث لحظي: فحص/تدوير/ربط/حذف/2FA |
| `POST :8002/api/v1/scraper/b2b/start` | بدء مهمة سحب B2B |
| `GET :8002/api/v1/tasks` | **قائمة المهام + إحصاءات مجمّعة** |
| `GET :8002/api/v1/tasks/{id}/status` | حالة مهمة واحدة |
| `POST :8002/api/v1/tasks/{id}/pause` · `/resume` · `/boost` | تحكم فعلي بالمهمة |
| `GET :8002/api/v1/scraper/b2b/results?task_id=…&format=xlsx` | تصدير النتائج (xlsx/csv/vcf/json) |
| `GET :8003/api/v1/whatsapp/channels` | قنوات الواتساب وصحتها |
| `GET :8003/api/v1/whatsapp/campaigns` | **الحملات الحقيقية + إحصاءات الإرسال والقنوات** |
| `POST :8003/api/v1/whatsapp/campaigns/send` | إطلاق حملة فعلية مع تدوير القنوات |
| `POST :8003/api/v1/whatsapp/campaigns/{id}/pause` · `/resume` | إيقاف/استئناف يحترمه العامل فعليًا |
| `POST :8003/api/v1/farm/snatcher/start` | بدء التقاط ليدز (AI Snatcher) على منصة |
| `GET :8003/api/v1/farm/tasks` | **مهام الالتقاط + الليدز الملتقطة + الإحصاءات** |
| `WS :8003/ws/v1/live-feed` | بث الأحداث الحية |
| `GET :8004/api/v1/backups` | **النسخ الاحتياطية + إحصاءات + آخر تدريب DR** |
| `POST :8004/api/v1/backups?kind=manual` | إنشاء أرشيف ZIP حقيقي على القرص |
| `POST :8004/api/v1/backups/{id}/verify` | التحقق من SHA-256 لكل ملف |
| `POST :8004/api/v1/backups/{id}/restore` | استرجاع معزول في `backups/_sandbox` |
| `GET :8004/api/v1/backups/{id}/download` | تنزيل الأرشيف |
| `POST :8004/api/v1/dr/drill` | تدريب كوارث حقيقي وقياس RTO |
| `GET :8004/api/v1/dr/schedule` | جدولة يومية حقيقية (مهمة خلفية) |
| `GET :8001/api/v1/accounts/` | **سجل الحسابات المُدارة + إحصاءات التغطية والصحة** |
| `POST :8001/api/v1/accounts/` | ربط حساب بعقدة بروكسي حقيقية (ويُخزَّن) |
| `POST :8001/api/v1/accounts/{id}/check` | فحص صلاحية: العقدة + 2FA + عمر الجلسة |
| `GET :8001/api/v1/accounts/{id}/totp` | رمز TOTP لحظي (RFC 6238) من المفتاح المخزّن |
| `POST :8001/api/v1/security/proxies/{id}/rotate` | تدوير عقدة محددة وتغيير عنوانها فعليًا |

**فحص الجاهزية:** كل خدمة تعرض `GET /health` يُرجع الحالة + زمن التشغيل
(و`redis_available` في خدمة السحب). مناسب لـ load balancer أو Docker healthcheck:

```bash
curl http://127.0.0.1:8002/health
# {"status":"ok","service":"scraping_queues","version":"1.0.0","redis_available":false,"uptime_seconds":42.3}
```

---

## الاختبارات

### فحص صحة شامل (موصى به — بدون Docker)

يتحقق من كل شيء في أمر واحد (15 فحصًا): الخدمات و`/health`، CORS، WebSocket،
**الأحداث الأمنية الحقيقية وبثها على :8001**،
**حملة واتساب فعلية (إيقاف يتجمّد → استئناف → اكتمال) + التقاط ليدز**،
**سجل الحسابات ورمز TOTP الحقيقي وتدوير العقد**،
تدفق سحب B2B كامل مع تصدير XLSX، **دورة حياة المهمة (بدء → إيقاف يتجمّد فعليًا →
استئناف → تصدير)**، **دورة النسخ الاحتياطي (إنشاء → تحقق → استرجاع معزول →
تدريب DR وقياس RTO)**، و17 شاشة ومراجعها.

```powershell
.\.venv\Scripts\python.exe tools\smoke_test.py               # كامل (~90s)
.\.venv\Scripts\python.exe tools\smoke_test.py --skip-b2b    # سريع (~30s)
.\.venv\Scripts\python.exe tools\smoke_test.py --skip-backup # بلا نسخ احتياطي (~70s)
.\.venv\Scripts\python.exe tools\smoke_test.py --b2b-target 500
```

الخروج `0` عند النجاح و`1` عند أي فشل — صالح لـ CI.

### اختبار محولات التكامل (بدون مفاتيح أو إنترنت)

```powershell
.\.venv\Scripts\python.exe tools\integration_selftest.py
```

يرفع خادم HTTP محليًا ويتحقق أن محولات Meta/Google/Twilio تبني طلبات حقيقية
(المسار، الترويسات، الحمولة، معرّف الرسالة) وأن غياب المفاتيح يمنع أي اتصال،
وأن `integrations/status` لا يُظهر أي سر. لا تُرسل هذه المحولات شيئًا إلى الإنترنت
إذا غابت المفاتيح، ولا تُحاكى نتائج نجاح.

### تدقيق عقود API

```powershell
.\.venv\Scripts\python.exe tools\api_contract_audit.py
```

يسحب `openapi.json` من الخدمات الأربع (أو `--offline` من `docs/api-contracts/`)،
ويفحص: مخططات المصادقة، اكتمال `summary/tags/responses`، وتطابق مسارات الواجهة النشطة
مع العقود. يكتب `docs/API_CONTRACT_REPORT.md` و`docs/api-contracts/audit.json`.
البنية فُحصت أيضًا بأداة REA `inspect_api_contract`، وأدلتها محفوظة في
`docs/api-contracts/rea-evidence.json`.

### AgentEnv لسيناريو الحملة (REA)

سُجّل السيناريو الحقيقي **إنشاء حملة → إيقاف → استئناف** من شاشة المزرعة، ثم صُدّر كحزمة
AgentEnv:

```powershell
# إعادة التحقق محليًا (يشغّل rea environment-serve مؤقتًا ثم يغلقه)
$env:PYTHONIOENCODING='utf-8'
python tools\check_agentenv.py docs\agent-env\nexus-campaign-replay
```

- `docs/agent-env/nexus-campaign-replay/` — 7 أدوات، وكل استدعاء (بما فيها الكتابات الثلاث)
  يُعاد من السجل. هذه هي الحزمة القابلة للاستخدام مع `agent-env run`.
- `docs/agent-env/nexus-campaign-2/` — نسخة تُخدم من الحالة المشتقة (4 قراءات)، لكنها لا
  تخدم الكتابات لأن REA لا يربط مسارات إجراءات مخصصة مثل `/campaigns/send` و`/pause`
  بهدف حالة. التفاصيل والقيود في `docs/agent-env/README.md`.

الحزمة تحتوي بيانات مسجّلة من نسخة البذرة؛ لا تنشرها خارج الفريق.

### اختبارات التكامل الأصلية (تتطلب Docker + Nginx)

```bash
python backend/tests/test_integration_suite.py
```

---

## استخدام العميل من الواجهة

```js
import { api } from "../client-sdk/nexus-api.js";

const proxies  = await api.antiBan.proxies();      // عُقد البروكسي
const channels = await api.whatsapp.channels();    // قنوات الواتساب
const task     = await api.scraping.startB2B({      // بدء مهمة سحب
  platform: "google_maps",
  keywords: "مطاعم",
  city: "الرياض",
  target_count: 500,
});

const status = await api.scraping.taskStatus(task.task_id);

const accounts = await api.antiBan.accounts();        // سجل الحسابات + الإحصاءات
const linked   = await api.antiBan.linkAccount({      // ربط حساب بعقدة بروكسي
  platform: "instagram",
  account_identifier: "متجر الرياض",
  totp_secret: "JBSWY3DPEHPK3PXP",
});
const totp = await api.antiBan.accountTotp(linked.id); // رمز 2FA لحظي

const backups = await api.backup.list();            // النسخ + إحصاءات DR
const backup  = await api.backup.create();          // أرشيف حقيقي على القرص
const drill   = await api.backup.drill();           // تدريب كوارث + RTO
```

للتشغيل خلف Nginx، عرّف العناوين قبل تحميل الـ module:

```html
<script>window.NEXUS_ENDPOINTS = { antiBan: "", scraping: "", whatsapp: "", backup: "" };</script>
```

### الأمان: المصادقة والصلاحيات والحدود

كل خدمة تنشر `BearerAuth` في OpenAPI وتضع `security` على كل عملية غير `/health`، مع `servers` يشير إلى `http://127.0.0.1:<port>` افتراضيًا. الفرض اختياري ثلاثي الأوضاع:

| الوضع | التفعيل | السلوك |
|---|---|---|
| `open` | لا متغيرات (الافتراضي المحلي) | الشاشات والفحص يعملان بلا رموز |
| `static` | `NEXUS_API_TOKEN=...` | طلبات `/api/` بلا `Authorization: Bearer <token>` → `401` + `WWW-Authenticate` |
| `jwt` | `NEXUS_JWT_SECRET=...` + مستخدمون | `POST /api/v1/auth/login` يُصدر رمز HS256 بأدوار `viewer`/`operator`/`admin` |

- **RBAC حسب الطريقة:** `viewer` قراءة فقط، `operator` قراءة+كتابة، `admin` الكل. `DELETE` و`POST /api/v1/dr/schedule` للأدمن فقط. `NEXUS_API_TOKEN` يعمل كصلاحية `admin` أيضًا.
- **تذاكر WebSocket:** `POST /api/v1/auth/ws-ticket` يُصدر تذكرة بمدة 60 ثانية مرتبطة بـ `scope`؛ يُمرَّر كـ `?ticket=` أو `?access_token=`. بدون تذكرة في وضع `static`/`jwt` يُرفض الـ upgrade بـ `4401`. عميل الواجهة يحدّث التذكرة كل 45 ثانية تلقائيًا.
- **CORS:** قائمة بيضاء صريحة في `NEXUS_CORS_ORIGINS` (لا `*`)، تغطي `:8080` و`:8443` محليًا.
- **حدود المعدل:** 600 req/min لكل IP في الخدمة + 20/min للدخول، و30 req/s على حافة Nginx (429 + `Retry-After`).
- **TLS محلي:** `:8443` بشهادة ذاتية؛ HSTS على HTTPS فقط. الإنتاج يحتاج نطاقًا وشهادة CA حقيقية.
- الأسرار تُوضع في `.env` (مستبعد من Git) ولا تُسجَّل في الشاشات.

```js
import { api, setAccessToken } from "../client-sdk/nexus-api.js";
setAccessToken("رمز-المستخدم-أو-الخدمة"); // يُرسل مع كل طلب
```

اختبار الأمان في-process بلا Docker:

```powershell
.\.venv\Scripts\python.exe tools\security_selftest.py   # open/static/jwt/RBAC/WS ticket/429/CORS
```

### التكاملات الخارجية

المحولات في `backend/shared/nexus_integrations.py` تستدعي نقاط المزوّد الحقيقية:
واتساب عبر Graph API مع قوالب معتمدة، Google Places/CSE، وTwilio Verify.
`GET /api/v1/integrations/status` يُظهر قيم `configured` فقط دون أي سر.

- `NEXUS_DELIVERY_MODE=demo` (الافتراضي): الحملة تُغيّر حالة الخلفية فعليًا وتُوسَم
  `delivery_mode: demo` دون أي اتصال بمزوّد.
- `live` يتطلب `WHATSAPP_ACCESS_TOKEN` و`WHATSAPP_PHONE_NUMBER_ID` و`template_name`
  معتمدًا من Meta؛ عند غيابها يُرفض الطلب بـ `503` بدل محاكاة نجاح.
- webhook الواتساب يتحقق من التوقيع `X-Hub-Signature-256` ويُرفض بدون توقيع صالح.
- النسخ السحابي: `cloud.configured=false` ما لم تُضبط `S3_BUCKET`/`R2_BUCKET` مع مفاتيح.

### النشر خارجيًا

قبل أي نشر، ولّد أسرار الإنتاج محليًا (لا تُطبع القيم على الشاشة):

```powershell
python tools/init_production_env.py --domain nexus.example.com
```

ينشئ `.env.production` ويملأ `NEXUS_API_TOKEN` و`NEXUS_JWT_SECRET` و`POSTGRES_PASSWORD`
و`WHATSAPP_WEBHOOK_VERIFY_TOKEN` و`NEXUS_USERS`، ويحفظ كلمات الدخول في
`deploy/initial_credentials.txt` (مستبعد من Git). حقول Meta/Google/Twilio/S3 تُترك فارغة
لتعبئتها يدويًا. إعادة التشغيل آمنة ولا تستبدل القيم الموجودة.

بدون VPS استخدم **`docs/CLOUDFLARE_TUNNEL.md`** (لا منافذ مفتوحة ولا شهادة Origin).
مع VPS استخدم **`docs/CLOUDFLARE_VPS.md`** وسكربت `deploy/vps/deploy.sh --domain ... --admin-ip ...`.

للحصول على رابط عام ثابت للواجهة **كعرض تصميمي ثابت فقط** (بدون API/WebSocket):
<https://nexus-lead-suite.pages.dev> — راجع **`docs/CLOUDFLARE_PAGES.md`**.
الأرقام هناك تصميمية، ويظهر شريط تنبيه بذلك تلقائيًا.
النشر التلقائي عند كل push: `.github/workflows/pages.yml` (يحتاج سرّي
`CLOUDFLARE_API_TOKEN` و`CLOUDFLARE_ACCOUNT_ID` في GitHub).
يوفّر إعداد Cloudflare + VPS يحجب IP الأصلي
(جدار ufw على نطاقات Cloudflare، رفض الوصول المباشر بـ `444`، شهادة Origin،
وPostgreSQL/Redis على loopback فقط). التنفيذ يحتاج نطاقًا وخادمًا ومفاتيح حقيقية.
لا يدّعي الكود امتثالًا قانونيًا أو موافقة Meta.

صفحتا `frontend/legal/privacy.html` و`frontend/legal/terms.html` جاهزتان كقالب،
ويجب تعبئة بيانات الكيان القانوني فيهما قبل مراجعة Meta أو البيع.

> لا تعرّض الخدمات للإنترنت بوضع `open`. النشر الفعلي يتطلب أسرارًا وشهادة موثوقة
> وموافقة المزوّدين على القوالب والحسابات.

---

## ربط الشاشات بالبيانات الحية

كل شاشة تحتوي على شارة حالة أسفل اليسار تُحدّث نفسها كل 30 ثانية.
السكربت: `frontend/client-sdk/live-badge.js` — لا يحتاج أي تعديل على تصميم الشاشة.

الشارة **صادقة** بشأن مصدر الأرقام:

| الشكل | المعنى |
|---|---|
| `LIVE · 4/4` | الخدمات الأربع متصلة **وهذه الشاشة مربوطة فعلًا** ببيانات حقيقية |
| `LIVE · 4/4 · تجريبي` | الخدمات متصلة، لكن أرقام الشاشة عرض تصميمي غير مربوط بالـ API |

للتصريح بأن شاشة مربوطة، أضف السمة على وسم `<html>`:

```html
<html lang="ar" dir="rtl" class="dark" data-nexus-bound="true">
```

> مراجع `client-sdk` تُحمَّل بـ `?v=N` لكسر كاش المتصفح عند تحديث السكربتات.

لربط أي رقم في أي شاشة، أضف سمة `data-live`:

```html
<span data-live="proxy-active" data-live-suffix=" بروكسي">24 بروكسي</span>
<span data-live="proxy-ping" data-live-suffix="ms">18ms</span>
<span data-live="channels-total">48</span>
```

**المفاتيح المدعومة:**

| المفتاح | المصدر | الوصف |
|---|---|---|
| `proxy-total` / `proxy-active` | `:8001` | عدد العُقد / النشطة |
| `proxy-ping` | `:8001` | متوسط الاستجابة (ms) |
| `proxy-health` | `:8001` | نسبة العُقد النشطة % |
| `proxy-status` | `:8001` | نص "البروكسي نشط (N مشفر)" |
| `channels-total` / `channels-warm` | `:8003` | إجمالي / الجاهزة |
| `channels-sent` | `:8003` | إجمالي المُرسل اليوم |
| `channels-health` | `:8003` | أعلى نسبة صحة % |

**الشاشات المربوطة حاليًا:**

| الشاشة | ما تم ربطه |
|---|---|
| `01_dashboard.html` | عدد البروكسي · نسبة الكفاءة · زمن الاستجابة · عدد القنوات |
| `02_social_tools.html` | أدوات تشغّل مهام حقيقية: سحب B2B من `:8002` · التقاط منافسين من `:8003` · متابعة تقدم المهام · ليدز وقنوات وعُقد من واجهات فعلية |
| `03_b2b_engine.html` | زر "تشغيل محرك السحب" يبدأ مهمة حقيقية · شريط تقدم حي · زر تحميل XLSX عند الاكتمال |
| `04_farm_automation.html` | حملات حقيقية (`send`/`pause`/`resume`) مع تقدم حي · إطلاق حملة من واجهة · مهمة التقاط AI Snatcher وليدزها · صحة عقد البروكسي وتدويرها · بث WebSocket لحظي |
| `05_whatsapp_center.html` | بث WebSocket حقيقي (`/ws/v1/live-feed`) · ping فعلي · صحة القنوات من الـ API |
| `06_chrome_studio.html` | ملفات متصفح حقيقية من سجل الحسابات · IP/مدينة/مزوّد/زمن من العقدة المرتبطة · فحص و2FA وتدوير IP يغيّر السجل فعليًا |
| `07_accounts_firewall.html` | سجل حسابات حقيقي · ربط/حذف · فحص صلاحية يلمس البروكسي و2FA · رموز TOTP لحظية · تدوير عقدة يغيّر IP فعليًا · استيراد CSV |
| `08_competitors_ads.html` | مهام التقاط فعلية · إطلاق AI Snatcher بكلمات نية الشراء · ليدز محفوظة وقابلة للتصدير CSV · بث لحظي لأحداث الالتقاط |
| `09_task_engine.html` | قائمة مهام حقيقية وإحصاءات من `GET /api/v1/tasks` · إنشاء مهمة · إيقاف/استئناف يوقف العامل فعليًا · توربو · تصدير XLSX لكل مهمة |
| `10_sentinel_radar.html` | بث أحداث أمنية حقيقي من `:8001` · RTT مقيس من pong · بحث وتصفية وحمولة JSON لكل حدث · فحص حساب يُولّد حدثًا مباشرًا |
| `11_fingerprint_hub.html` | بيئات حسابات فعلية مرتبطة بعُقد بروكسي · تصفية حسب المنصة · فحص صلاحية · رمز TOTP لحظي · تدوير عقدة يغيّر IP · معرّف مشتّق محليًا وموسوم صراحةً |
| `12_threat_stream.html` | سجل دفاع من أحداث فعلية · فحص شامل لكل الحسابات يبث أحداثه لحظيًا · تصفية بالخطورة · إحصاءات من حالة الحسابات والعُقد |
| `13_cloud_backup_dr.html` | إنشاء أرشيف ZIP حقيقي · تحقق SHA-256 لكل ملف · استرجاع معزول · تدريب DR وقياس RTO · جدولة يومية · تنزيل/حذف |
| `_extras/live_campaign_monitor.html` | مراقبة حملات فعلية + بث `:8003/ws/v1/live-feed` · RTT من pong · سجل أحداث حقيقي (كانت تصدير Stitch معطوبًا بأسطر TypeScript داخل سكربت) |
| `_extras/social_platforms_queue.html` | سجل مهام سحب حقيقي من `:8002` · إيقاف/استئناف يوقف العامل فعليًا · منصات الحسابات وعُقد `:8001` · أحداث أمنية حقيقية |
| `_extras/whatsapp_center_alt.html` | حملات `:8003` مع إيقاف/استئناف فعلي · قنوات حقيقية · بث `:8003/ws/v1/live-feed` |
| `_extras/marketing_automation_suite.html` | ليدز مزرعة وحملات ومهام من الخدمات الثلاث · زر إطلاق التقاط يستدعي `POST :8003/api/v1/farm/snatcher/start` |

> لم تبقَ شاشة عرض تصميمي: كل الشاشات السبع عشرة تصرّح بربطها عبر `data-nexus-bound="true"`.

**ما تفعله شاشة 02 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| قائمة المهام والإحصاءات | `GET :8002/api/v1/tasks?limit=20` |
| بدء سحب B2B | `POST :8002/api/v1/scraper/b2b/start` |
| إطلاق التقاط المنافسين | `POST :8003/api/v1/farm/snatcher/start` |
| ليدز المزرعة | `GET :8003/api/v1/farm/tasks` |
| القنوات والعُقد | `GET :8003/api/v1/whatsapp/channels` · `GET :8001/api/v1/security/proxies/status` |

> كل أداة في الشاشة إما تستدعي واجهة فعلية أو تفتح شاشة مربوطة؛
> لا يوجد زر يغيّر أرقامًا محلية فقط.

**ما تفعله شاشة 08 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| تحميل مهام الالتقاط والليدز | `GET :8003/api/v1/farm/tasks` |
| إطلاق مهمة | `POST :8003/api/v1/farm/snatcher/start` |
| أحداث الالتقاط لحظيًا | `WS :8003/ws/v1/live-feed` |
| تصدير الليدز | CSV محلي من بيانات الواجهة (لا خادم وهمي) |

> الشاشة تقول صراحةً إن واجهة إعلانات حقيقية غير متوفرة؛ لذلك تعرض
> ليدز التقاط فعلية بدل أرقام إعلانات مُخترعة.

**ما تفعله شاشة 09 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| تحميل القائمة والإحصاءات | `GET :8002/api/v1/tasks?limit=50` |
| إنشاء مهمة | `POST :8002/api/v1/scraper/b2b/start` |
| إيقاف / استئناف | `POST :8002/api/v1/tasks/{id}/pause` · `/resume` |
| تسريع | `POST :8002/api/v1/tasks/{id}/boost` |
| تحميل النتائج | `GET :8002/api/v1/scraper/b2b/results?task_id=…&format=xlsx` |

> الإيقاف ليس تجميليًا: العامل الخلفي يتحقق من الحالة ويمنع تجاوزها، فيتجمّد
> `processed_count` فعليًا حتى الاستئناف (مغطّى باختبار `tasks · دورة حياة كاملة`).

**ما تفعله شاشة 04 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| تحميل الحملات والإحصاءات | `GET :8003/api/v1/whatsapp/campaigns` |
| إطلاق حملة من النافذة | `POST :8003/api/v1/whatsapp/campaigns/send` |
| إيقاف / استئناف | `POST :8003/api/v1/whatsapp/campaigns/{id}/pause` · `/resume` |
| بدء التقاط المنافسين | `POST :8003/api/v1/farm/snatcher/start` |
| متابعة الليدز والمهام | `GET :8003/api/v1/farm/tasks` |
| أحداث الإرسال والالتقاط لحظيًا | `WS :8003/ws/v1/live-feed` |
| صحة العقد وتدويرها | `GET :8001/api/v1/security/proxies/status` · `POST …/{id}/rotate` |

> الإيقاف هنا حقيقي: العامل ينتظر في حلقة بدل تجاوز الأمر، فيتجمّد
> `sent_count` حتى الاستئناف. الليدز الملتقطة تُخزَّن في سجل الخدمة وتظهر
> فورًا في الشاشة عبر البث المباشر واستطلاع `farm/tasks`.

**ما تفعله شاشة 07 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| تحميل الحسابات والإحصاءات | `GET :8001/api/v1/accounts/` |
| ربط حساب جديد | `POST :8001/api/v1/accounts/` |
| فحص الصلاحية | `POST :8001/api/v1/accounts/{id}/check` |
| رمز 2FA لحظي | `GET :8001/api/v1/accounts/{id}/totp` |
| حذف حساب | `DELETE :8001/api/v1/accounts/{id}` |
| تدوير عقدة (يغيّر IP) | `POST :8001/api/v1/security/proxies/{id}/rotate` |
| استيراد CSV | `POST :8001/api/v1/accounts/` لكل سطر |

> زر «فحص الصلاحية» ليس مؤقّتًا تجميليًا: يتحقق من وجود العقدة وحالتها وزمن
> استجابتها، ومن وجود مفتاح TOTP، ومن عمر الجلسة — ويُعيد النتائج مفصّلة.
> ورموز 2FA تُحتسب من المفاتيح المخزّنة وفق RFC 6238 (6 أرقام + عدّاد 30 ثانية).

**ما تفعله الشاشتان 10 و12 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| لقطة الأحداث والإحصاءات | `GET :8001/api/v1/security/events?limit=60` |
| البث اللحظي + `ping` لقياس RTT | `WS :8001/ws/v1/security-events` |
| توليد حدث فحص | `POST :8001/api/v1/accounts/{id}/check` |
| فحص شامل (شاشة 12) | نفس الطلب لكل حساب على حدة |

> الأحداث تُولَّد فقط من إجراءات فعلية (فحص، تدوير، ربط، حذف، توليد 2FA)
> ولا تُحاكى بمؤقتات. رمز 2FA نفسه لا يُخزَّن في سجل الأحداث.

**ما تفعله شاشة 11 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| تحميل البيئات والإحصاءات | `GET :8001/api/v1/accounts/` |
| تحميل العُقد | `GET :8001/api/v1/security/proxies/status` |
| فحص بيئة | `POST :8001/api/v1/accounts/{id}/check` |
| رمز 2FA لحظي | `GET :8001/api/v1/accounts/{id}/totp` |
| تدوير العقدة المرتبطة | `POST :8001/api/v1/security/proxies/{id}/rotate` |

> المعرّف المعروض (`ENV-…`) تجزئة محلية من معرّف الحساب وعنوان العقدة، والشاشة
> تقول ذلك صراحةً — لا تُدّعي أنها بصمة متصفح فعلية أو تتبّعًا لأجهزة حقيقية.

**ما تفعله شاشة 13 على الخدمة الحقيقية:**

| الإجراء | الطلب |
|---|---|
| تحميل الخزينة والإحصاءات | `GET :8004/api/v1/backups?limit=50` |
| إنشاء نسخة | `POST :8004/api/v1/backups?kind=manual` |
| فحص السلامة | `POST :8004/api/v1/backups/{id}/verify` |
| استرجاع معزول | `POST :8004/api/v1/backups/{id}/restore` |
| تنزيل | `GET :8004/api/v1/backups/{id}/download` |
| تدريب كوارث | `POST :8004/api/v1/dr/drill` |
| الجدولة اليومية | `POST :8004/api/v1/dr/schedule` |

> الاسترجاع **لا يمسّ** البيانات الحية: يُفك الأرشيف في `backups/_sandbox/<id>`
> ويُتحقق من بصمة كل ملف. و`S3/R2` غير مُهيّأ (لا بيانات اعتماد) — الخدمة تعلن
> ذلك صراحةً عبر `cloud.configured=false` بدل الإيحاء الكاذب.

### خدمة النسخ الاحتياطي (`:8004`)

| القدرة | التفصيل |
|---|---|
| الأرشيف | ZIP فعلي لملفات المشروع + لقطة حية للمهام والليدز من `:8002` |
| البصمات | SHA-256 + MD5 للأرشيف، وSHA-256 لكل ملف داخل `manifest.json` |
| الاسترجاع | بيئة معزولة (Sandbox) + تحقق بعد الاستخراج |
| التدريب | إنشاء → تحقق → استرجاع، وقياس **RTO** فعلي وحفظ السجل |
| الاستبقاء | عدد أقصى + عمر أقصى + حذف تلقائي للأقدم |
| الجدولة | مهمة خلفية يومية حقيقية (`backup.schedule` محفوظة في `index.json`) |
| الاستعادة الذاتية | إن ضاع `index.json` يُعاد بناؤه من ملفات ZIP على القرص |

الأرقام غير المربوطة تحمل `title="قيمة تجريبية — غير مربوطة بالـ API"` عند المرور عليها.

**لقطات من التشغيل الفعلي:** `docs/preview/shot-extra-live.png` · `shot-extra-queue.png` · `shot-extra-wa.png` · `shot-extra-marketing.png` · `docs/preview/shot-01.png` · `shot-02.png` · `shot-03.png` · `shot-04.png` · `shot-05.png` · `shot-06.png` · `shot-07.png` · `shot-08.png` · `shot-09.png` · `shot-10.png` · `shot-11.png` · `shot-12.png` · `shot-13.png`

---

## ملاحظات

- ملفات `frontend/screens/*.html` تعتمد على Tailwind CDN — تحتاج إنترنت للمعاينة المحلية.
- الأسرار تُوضع في `.env` فقط، وهو مستثنى من Git.
- شاشات `_extras` نسخ بديلة/تجريبية لم تُربط في الـ manifest الأساسي.
- **Redis اختياري محليًا:** خدمة `scraping_queues` تكتشف غيابه وتعمل in-memory (بدون Celery).
- `run-local.ps1` ينشئ `.venv` ويثبّت الحزم تلقائيًا عند أول تشغيل.
