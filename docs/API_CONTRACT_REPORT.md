# تقرير عقود API — Nexus Lead & Social Suite

> مُولَّد آليًا بواسطة `tools/api_contract_audit.py` من `openapi.json` الحقيقي للخدمات الأربع.
> فحص البنية عبر REA `inspect_api_contract`، وفحص الأمان والتغطية محليًا.
> تاريخ التوليد: `2026-11-30T17:54:27+00:00`

## الملخص التنفيذي

- **4 خدمات · 43 عملية API معلنة.**
- **0 خدمات بلا أي مخطط مصادقة** (`securitySchemes` فارغ): لا يوجد.
- الواجهة النشطة تستدعي **147** مسارًا API من **19** ملفًا.
- مراجع واجهة نشطة غير مطابقة لعقد معلن: **0**.
- ملفات SDK غير مستوردة تحتوي مراجع قديمة: **0** ملف.
- مخطط `BearerAuth` معلن على كل عملية غير `/health`، لكن **فرضه اختياري**: يتفعّل عند ضبط `NEXUS_API_TOKEN`، ويبقى مفتوحًا محليًا بدونه. WebSocket لا يمر عبر هذا الحارس، وTLS/rate limiting خارج نطاق هذا التدقيق.

## جدول الخدمات

| الخدمة | المنفذ | OpenAPI | العمليات | مخططات الأمان | Servers |
|---|---|---|---|---|---|
| anti_ban_gateway | 8001 | 3.1.0 | 13 | 1 | 1 |
| scraping_queues | 8002 | 3.1.0 | 8 | 1 | 1 |
| whatsapp_dispatcher | 8003 | 3.1.0 | 11 | 1 | 1 |
| backup_dr | 8004 | 3.1.0 | 11 | 1 | 1 |

## العمليات المعلنة

### anti_ban_gateway — `:8001`

**Nexus Anti-Ban & Proxy Gateway** · v1.0.0

| Method | Path | Summary | Tags |
|---|---|---|---|
| GET | `/health` | Health Check | Ops |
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
| GET | `/health` | Health Check | Ops |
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
| GET | `/health` | Health Check | Ops |
| POST | `/api/v1/whatsapp/validate-bulk` | Validate Phone Numbers Bulk | WhatsApp Validator |
| GET | `/api/v1/whatsapp/channels` | Get Sending Channels | WhatsApp Channels |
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
| GET | `/health` | Health | Ops |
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
| anti_ban_gateway | 53 |
| backup_dr | 25 |
| scraping_queues | 23 |
| whatsapp_dispatcher | 46 |

كل مراجع `/api/v1/...` النشطة تطابقت مع مسار معلن (مع تطبيع المعاملات).

## أدلة REA

| الخدمة | Evidence ID |
|---|---|
| anti_ban_gateway | `ev_1dd7a0445e66923104e3ded588d22f6b7ffc08b9587d1771ab7e57036af1d7ea` |
| scraping_queues | `ev_7ffc37f10dc6081abf50036a1efabb6779dad77a8e995acbb2d7c472ed97ad80` |
| whatsapp_dispatcher | `ev_71b0fa85712fc939dcb3ff26cd70e5372e6f691a66646f89b9678d81abf5a26e` |
| backup_dr | `ev_9d6ea84345470f2faa92fa38ea54ae7a0cd300066889a42c77d5993f07e02f29` |

## الملفات

- `docs/api-contracts/anti_ban_gateway.openapi.json`
- `docs/api-contracts/scraping_queues.openapi.json`
- `docs/api-contracts/whatsapp_dispatcher.openapi.json`
- `docs/api-contracts/backup_dr.openapi.json`
- `docs/api-contracts/audit.json`

