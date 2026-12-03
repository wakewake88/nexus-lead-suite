# نشر الواجهة الثابتة على Cloudflare Pages

> **مهم:** هذه الصفحات على `*.pages.dev` هي **عرض تصميمي ثابت فقط**. لا يوجد API،
> ولا PostgreSQL، ولا WebSocket، ولا إرسال واتساب. كل الأرقام تصميمية، ويظهر
> شريط تنبيه ثابت أعلى الصفحات يوضح ذلك. التطبيق الحقيقي يعمل عبر Docker محليًا
> أو عبر Cloudflare Tunnel.

## المتطلبات

- Node.js 18+ (متوفر: `node -v`).
- حساب Cloudflare (مجاني).
- تسجيل دخول Wrangler مرة واحدة:

```powershell
npx wrangler login
```

يفتح المتصفح وتوافق على الصلاحيات. للتحقق:

```powershell
npx wrangler whoami
```

## الإنشاء والنشر

```powershell
cd "C:\Users\w\Documents\Default Project\nexus-lead-suite"

# مرة واحدة فقط: إنشاء مشروع Pages
npx wrangler pages project create nexus-lead-suite --production-branch main

# كل تحديث: نشر مجلد frontend
npx wrangler pages deploy frontend --project-name nexus-lead-suite --branch main
```

بعد النشر يظهر رابط من نوع:

```
https://nexus-lead-suite.pages.dev
```

**الرابط المنشور حاليًا:** <https://nexus-lead-suite.pages.dev>

للتحقق من النسخة المنشورة (تحويلات + لافتة + إزالة ادعاء API):

```powershell
node tools/check_pages.mjs
```

> إن ظهر خطأ `Authentication error` عند إنشاء المشروع، استخدم `--force` **مرة واحدة فقط**
> لإنشاء مشروع Pages مباشرة (بدون تفويض Workers)، ثم لا تستخدمه في النشر العادي.

## النشر التلقائي عبر GitHub Actions

الملف `.github/workflows/pages.yml` ينشر `frontend/` تلقائيًا عند كل push على `main`
(أو يدويًا من تبويب Actions → Run workflow). يحتاج إعداد سرّين في المستودع:

اذهب إلى GitHub → **Settings → Secrets and variables → Actions → New repository secret**:

| الاسم | القيمة |
|---|---|
| `CLOUDFLARE_API_TOKEN` | توكن بصلاحية **Account → Cloudflare Pages → Edit** |
| `CLOUDFLARE_ACCOUNT_ID` | Account ID من لوحة Cloudflare (Overview → Account ID) |

> لا تضع التوكن في أي ملف داخل المستودع. بعد إضافته كـ Secret، يمكنك حذف أي نسخة
> محلية منه. إن لم يُضف السرّان، سيفشل الـ workflow فقط، ولن يتأثر الموقع الحالي.

## ما الذي يُنشر؟

- `frontend/index.html` → يحوّل إلى `/screens/index.html`.
- `frontend/screens/**` → شاشات Stitch.
- `frontend/legal/**` → الخصوصية والشروط.
- `frontend/client-sdk/**` → سكربتات الواجهة (بدون أسرار).
- `frontend/_worker.js` → يحقن شريط «عرض ثابت» ويحوّل الجذر.
- `frontend/_headers` → رؤوس أمان أساسية.

## القيود المعروفة

| الميزة | على Pages |
|---|---|
| شاشات التصميم | ✅ تعمل |
| الأرقام الحية من API | ❌ لا يوجد API |
| WebSocket / Live Feed | ❌ غير متاح |
| تسجيل الدخول / الصلاحيات | ❌ لا يوجد خادم |
| إرسال واتساب | ❌ غير متاح |
| رفع نسخ احتياطي | ❌ غير متاح |

## التحديث والحذف

```powershell
# تحديث بعد أي تعديل في frontend
npx wrangler pages deploy frontend --project-name nexus-lead-suite --branch main
```

لحذف المشروع: لوحة Cloudflare → Workers & Pages → المشروع → Settings → Delete.

## عند شراء نطاق لاحقًا

1. أضف النطاق إلى Cloudflare.
2. إما تربطه بمشروع Pages (Custom domain) للعرض الثابت،
3. أو (للأفضل) تستخدم Cloudflare Tunnel الدائم مع Docker وفق `docs/CLOUDFLARE_TUNNEL.md`.
