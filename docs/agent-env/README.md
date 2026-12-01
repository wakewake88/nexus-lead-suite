# AgentEnv — سيناريو حملة واتساب (إنشاء → إيقاف → استئناف)

هذه الحزمة تنتجها أداة REA من **تسجيل واحد** لشاشة المزرعة الحقيقية
(`frontend/screens/04_farm_automation.html`) فوق نسخة البذرة المحلية.

## الملفات

| المسار | الوصف |
|---|---|
| `scenario-campaign.json` | السيناريو الحقيقي: طلب قراءة مزدوج، إنشاء حملتين، إيقاف، استئناف، وقراءة كل كائن بعد الكتابة. |
| `capture-campaign-v2.evidence.json` | دليل REA الكامل للالتقاط (65 معاملة شبكية). |
| `capture-campaign-v2.record.json` | السجل المفرد الذي يستهلكه `rea environment-build`. |
| `nexus-campaign-replay/` | حزمة AgentEnv النهائية: 7 أدوات، الكتابات الثلاث تُعاد من السجل. |
| `nexus-campaign-2/` | نسخة تُخدم من الحالة المشتقة (4 أدوات قراءة فقط). |
| `build-state.json` | تقرير البناء: التغطية، سبب حجب الكتابات، وقائمة الأدوات. |

## لماذا `--replay-only`؟

كل كتابات هذا الـ API مسارات إجراءات مخصصة، لا عمليات CRUD على مسار الكيان:

- `POST /api/v1/whatsapp/campaigns/send`
- `POST /api/v1/whatsapp/campaigns/{uuid}/pause`
- `POST /api/v1/whatsapp/campaigns/{uuid}/resume`

REA يبني أهداف الحالة للكتابة من عناصر الكيان (`GET /campaigns/{uuid}`) وعملياته
المباشرة. تقرير البناء أعاد `no-state-target` لكل الكتابات الثلاث، مع النص:
«Some route forms may not be supported as mutation targets». هذا قيد في نموذج
الحالة، وليس نقصًا في التسجيل: القراءات المزدوجة والقراءة بعد كل كتابة مسجّلة.

لذلك:

- `nexus-campaign-2` = قراءات من الحالة (4 أدوات)، والكتابات محجوبة.
- `nexus-campaign-replay` = كل الأدوات السبعة، كل استدعاء يُعاد من السجل
  (`rea environment-serve --replay-only`). هذا هو المسار الذي يعيد تشغيل
  السيناريو آليًا دون لمس الخدمات الحية.

## التحقق

```powershell
$env:PYTHONIOENCODING='utf-8'
python tools\check_agentenv.py docs\agent-env\nexus-campaign-replay
```

يشغّل الخادم على منفذ حر، ينفذ مصافحة MCP، ثم يستدعي:

- `get_farm_tasks`
- `post_whatsapp_campaigns_send` (بالجسم المسجّل نفسه)
- `post_whatsapp_campaigns_pause_by_uuid`
- `post_whatsapp_campaigns_resume_by_uuid`

النتيجة المتوقعة: `tools (7)` و`status` = `200` لكل استدعاء، مع أجسام
`queued` ثم `paused` ثم `running`.

## التشغيل بـ agent-env

```sh
cd docs/agent-env/nexus-campaign-replay
agent-env run .
```

يتطلب Docker و`agent-env` CLI. الحزمة تحوي Dockerfile يثبت `rea-agents@6.9.0`
ويشغّل `rea environment-serve --replay-only`. ملف `tasks/smoke.json` يتحقق من
عدد الأدوات (7) ومن استجابة `get_farm_tasks`.

## الأمان والخصوصية

- `evidence.json` يحوي أجسام الطلبات والاستجابات كاملة، بما فيها أسماء الحملات
  والأرقام التجريبية. لا تنشر الحزمة خارج الفريق.
- الأسرار/الرؤوس الحساسة تُحجب تلقائيًا، لكن بيانات الأعمال ليست سرية بالبنية.
- إعادة التشغيل لا تنفّذ أي كتابة على الخدمات الحية؛ إنها تعيد استجابات مسجّلة.

## إعادة التسجيل

نقطة البداية تستخدم نسخة التقاط من الشاشة:
`frontend/screens/_agentenv/04_farm_automation.html`. جميع الشاشات الآن same-origin عبر
Nginx، وتحقن `client-sdk/auth.js` لتمرير الرمز وتذاكر WS؛ في وضع `open` المحلي لا تُرسل
رموز، لذا يبقى الالتقاط القديم صالحًا.
ثم:

```powershell
& "$env:APPDATA\npm\rea.cmd" capture-browser-scenario docs\agent-env\scenario-campaign.json `
  --detail summary --evidence_output docs\agent-env\capture-campaign-v3.evidence.json
python tools\extract_agentenv_record.py docs\agent-env\capture-campaign-v3.evidence.json docs\agent-env\capture-campaign-v3.record.json
& "$env:APPDATA\npm\rea.cmd" environment-build docs\agent-env\capture-campaign-v3.record.json `
  docs\agent-env\nexus-campaign-v3 --name nexus-campaign-env

# ثم حوّلها إلى نسخة replay كاملة الأدوات
python tools\make_agentenv_replay.py docs\agent-env\nexus-campaign-v3 docs\agent-env\nexus-campaign-v3-replay
```

استخدم أسماء حملات جديدة في كل تسجيل، وتذكّر أن إنشاء الحملة يرسل رسائل
محاكاة إلى الأرقام التجريبية داخل الخدمة فقط.
