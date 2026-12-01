# تقرير عقود API — Nexus Lead & Social Suite

> مُولَّد آليًا بواسطة `tools/api_contract_audit.py` من `openapi.json` الحقيقي للخدمات الأربع.
> فحص البنية عبر REA `inspect_api_contract`، وفحص الأمان والتغطية محليًا.
> نطاق REA: العمليات المضمّنة تحت `paths` فقط؛ لا يحل `$ref` ولا يتحقق من التنفيذ وقت التشغيل أو الصلاحيات.
> تاريخ التوليد: `2026-12-01T11:59:24+00:00`

## الملخص التنفيذي

- **4 خدمات · 60 عملية API معلنة.**
- **0 خدمات بلا أي مخطط مصادقة** (`securitySchemes` فارغ): لا يوجد.
- الواجهة النشطة تستدعي **149** مسارًا API من **20** ملفًا.
- مراجع واجهة نشطة غير مطابقة لعقد معلن: **0**.
- ملفات SDK غير مستوردة تحتوي مراجع قديمة: **0** ملف.
- مخطط `BearerAuth` معلن على كل عملية غير `/health`، لكن **فرضه اختياري**: يتفعّل عند ضبط `NEXUS_API_TOKEN`، ويبقى مفتوحًا محليًا بدونه (وضع `jwt` متاح عبر `NEXUS_JWT_SECRET`). WebSocket لا يمر عبر حارس HTTP بل عبر تذكرة قصيرة، وTLS/rate limiting خارج نطاق هذا التدقيق.

## جدول الخدمات

| الخدمة | المنفذ | OpenAPI | العمليات | مخططات الأمان | Servers |
|---|---|---|---|---|---|
| anti_ban_gateway | 8001 | 3.1.0 | 18 | 1 | 1 |
| scraping_queues | 8002 | 3.1.0 | 13 | 1 | 1 |
| whatsapp_dispatcher | 8003 | 3.1.0 | 15 | 1 | 1 |
| backup_dr | 8004 | 3.1.0 | 14 | 1 | 1 |

## العمليات المعلنة

### anti_ban_gateway — `:8001`

**Nexus Anti-Ban & Proxy Gateway** · v1.0.0

| Method | Path | Summary | Tags |
|---|---|---|---|
| POST | `/api/v1/auth/login` | Issue a role access token | Authentication |
| POST | `/api/v1/auth/ws-ticket` | Issue a short-lived WebSocket ticket | Authentication |
| GET | `/health` | Health Check | Ops |
| GET | `/api/v1/integrations/status` | Provider configuration flags (no secrets) | Integrations |
| POST | `/api/v1/integrations/twilio/verify/start` | Send a real SMS verification code | Integrations |
| POST | `/api/v1/integrations/twilio/verify/check` | Confirm a real Twilio code | Integrations |
| GET | `/api/v1/security/proxies/status` | Get Proxies Status | Proxies & Security |
| GET | `/api/v1/security/events` | List Security Events | Security Events |
| POST | `/api/v1/security/rotate-ip` | Rotate Ip Node | Proxies & Security |
| POST | `/api/v1/accounts/link` | Link Account | Account Management |
| GET | `/api/v1/accounts/` | List Accounts | Account Management |
| POST | `/api/v1/accounts/` | Link Account | Account Management |
| GET | `/api/v1/accounts/{account_id}` | Get Account | Account Management |
| DELETE | `/api/v1/accounts/{account_id}` | Delete Account | Account Management |
| POST | `/api/v1/accounts/{account_id}/check` | Check Account | Account Management |
| GET | `/api/v1/accounts/{account_id}/totp` | Account Totp | Account Management |
| POST | `/api/v1/security/proxies/{proxy_id}/rotate` | Rotate Specific Proxy | Proxies & Security |
| POST | `/api/v1/security/totp/generate` | Generate Totp Code | Security & Auth |

### scraping_queues — `:8002`

**Nexus Distributed Scraping & Extraction Engine** · v1.0.0

| Method | Path | Summary | Tags |
|---|---|---|---|
| POST | `/api/v1/auth/login` | Issue a role access token | Authentication |
| POST | `/api/v1/auth/ws-ticket` | Issue a short-lived WebSocket ticket | Authentication |
| GET | `/health` | Health Check | Ops |
| GET | `/api/v1/integrations/status` | Provider configuration flags (no secrets) | Integrations |
| POST | `/api/v1/integrations/google/places` | Real Google Places text search | Integrations |
| POST | `/api/v1/integrations/google/search` | Real Google Custom Search | Integrations |
| POST | `/api/v1/scraper/b2b/start` | Start B2B Scraping Job | Scraping Engine |
| GET | `/api/v1/tasks/{task_id}/status` | Get Task Status | Task Queue & Control |
| GET | `/api/v1/tasks` | List Tasks | Task Queue & Control |
| POST | `/api/v1/tasks/{task_id}/pause` | Pause Task | Task Queue & Control |
| POST | `/api/v1/tasks/{task_id}/resume` | Resume Task | Task Queue & Control |
| POST | `/api/v1/tasks/{task_id}/boost` | Boost Task Turbo Mode | Task Queue & Control |
| GET | `/api/v1/scraper/b2b/results` | Export Leads | Data Export |

### whatsapp_dispatcher — `:8003`

**Nexus WhatsApp & Farm Automation Engine** · v1.0.0

| Method | Path | Summary | Tags |
|---|---|---|---|
| POST | `/api/v1/auth/login` | Issue a role access token | Authentication |
| POST | `/api/v1/auth/ws-ticket` | Issue a short-lived WebSocket ticket | Authentication |
| GET | `/health` | Health Check | Ops |
| POST | `/api/v1/whatsapp/validate-bulk` | Validate Phone Numbers Bulk | WhatsApp Validator |
| GET | `/api/v1/whatsapp/channels` | Get Sending Channels | WhatsApp Channels |
| GET | `/api/v1/integrations/status` | Provider configuration flags (no secrets) | Integrations |
| POST | `/api/v1/integrations/whatsapp/webhook` | Meta WhatsApp webhook | Integrations |
| POST | `/api/v1/whatsapp/campaigns/send` | Create And Dispatch Campaign | WhatsApp Campaigns |
| GET | `/api/v1/whatsapp/campaigns` | List Campaigns | WhatsApp Campaigns |
| GET | `/api/v1/whatsapp/campaigns/{campaign_id}` | Get Campaign | WhatsApp Campaigns |
| POST | `/api/v1/whatsapp/campaigns/{campaign_id}/pause` | Pause Campaign | WhatsApp Campaigns |
| POST | `/api/v1/whatsapp/campaigns/{campaign_id}/resume` | Resume Campaign | WhatsApp Campaigns |
| POST | `/api/v1/farm/snatcher/start` | Start Competitor Snatcher | Farm & AI Spy |
| GET | `/api/v1/farm/tasks` | List Farm Tasks | Farm & AI Spy |
| GET | `/api/v1/farm/tasks/{task_id}` | Get Farm Task | Farm & AI Spy |

### backup_dr — `:8004`

**Nexus Cloud Backup & Disaster Recovery** · v1.0.0

| Method | Path | Summary | Tags |
|---|---|---|---|
| POST | `/api/v1/auth/login` | Issue a role access token | Authentication |
| POST | `/api/v1/auth/ws-ticket` | Issue a short-lived WebSocket ticket | Authentication |
| GET | `/health` | Health | Ops |
| GET | `/api/v1/integrations/status` | Provider configuration flags (no secrets) | Integrations |
| GET | `/api/v1/backups` | List Backups | Backups |
| POST | `/api/v1/backups` | Create Backup | Backups |
| GET | `/api/v1/backups/{backup_id}/download` | Download Backup | Backups |
| POST | `/api/v1/backups/{backup_id}/verify` | Verify Backup | Backups |
| POST | `/api/v1/backups/{backup_id}/restore` | Restore Backup | Disaster Recovery |
| DELETE | `/api/v1/backups/{backup_id}` | Delete Backup | Backups |
| POST | `/api/v1/dr/drill` | Run Dr Drill | Disaster Recovery |
| POST | `/api/v1/dr/sync` | Test Sync | Disaster Recovery |
| GET | `/api/v1/dr/schedule` | Get Schedule | Disaster Recovery |
| POST | `/api/v1/dr/schedule` | Set Schedule | Disaster Recovery |

## الأمان والعقد

- لا توجد ملاحظات.

> **حدود الفحص:** REA يفحص العمليات المعلنة تحت `paths` فقط، ولا يحل `$ref` أو يتحقق من السلوك وقت التشغيل أو الصلاحيات. النتائج هنا وصف للعقد، وليست إثباتًا للأمان.

## تغطية الواجهة

| الخدمة | مراجع مطابقة |
|---|---|
| anti_ban_gateway | 55 |
| backup_dr | 27 |
| scraping_queues | 25 |
| whatsapp_dispatcher | 48 |

كل مراجع `/api/v1/...` النشطة تطابقت مع مسار معلن (مع تطبيع المعاملات).

## أدلة REA

| الخدمة | Evidence ID |
|---|---|
| anti_ban_gateway | `ev_7140c8cef892636f2ef92cad8a0e6d5103c7145cf9ef1656c0140bd84b8347ec` |
| scraping_queues | `ev_a572571e1572caa81b835035c2e337afc4aa589685511190087a4160a1b6884d` |
| whatsapp_dispatcher | `ev_4faccc5e2983e6e7b69d92b33a8068f5cbaeab98ec67e1b2caea10873398bf1e` |
| backup_dr | `ev_d2c9c0fe527f10f395e30dcced7b1cf387bbd15441ddf7ef4ab4b6cda36d344f` |

## الملفات

- `docs/api-contracts/anti_ban_gateway.openapi.json`
- `docs/api-contracts/scraping_queues.openapi.json`
- `docs/api-contracts/whatsapp_dispatcher.openapi.json`
- `docs/api-contracts/backup_dr.openapi.json`
- `docs/api-contracts/audit.json`

