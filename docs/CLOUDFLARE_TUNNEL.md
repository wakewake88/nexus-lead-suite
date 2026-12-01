# النشر عبر Cloudflare Tunnel (بدون VPS وبدون فتح منافذ)

هذا هو الحل عندما لا يوجد VPS: حاوية `cloudflared` تتصل بـ Cloudflare للخارج، فيصل الزائر
إلى النطاق دون معرفة IP جهازك، ودون port forwarding أو شهادة Origin على الخادم.

> الشرط الوحيد: جهاز يشغّل Docker ويبقى شغّالًا 24/7 (Windows مع Docker Desktop،
> أو سيرفر صغير، أو VPS). لا يحتاج عنوان IP عام.

## ٠) بدون نطاق (اختبار فقط): Quick Tunnel

لو معندكش نطاق، تقدر تجرّب فورًا برابط عشوائي مجاني:

```powershell
docker compose -f deploy/docker-compose.yml `
  -f deploy/docker-compose.quick-tunnel.yml up -d --build
docker logs nexus_quick_tunnel 2>&1 | Select-String trycloudflare
```

الرابط هيظهر في السجلات بشكل `https://xxxx.trycloudflare.com`، **يتغيّر مع كل restart**،
ومفيش TLS ثابت أو DNS تحت سيطرتك. للاستخدام الدائم لازم نطاق مضاف إلى Cloudflare
والطريقة الموضحة أدناه.

## ١) أنشئ الـ Tunnel في Cloudflare

1. افتح <https://one.dash.cloudflare.com> → **Networks → Tunnels → Create a tunnel**.
2. اختر **Cloudflared**، وسمّه `nexus-suite`.
3. في خطوة **Install/Environment** اختر **Docker**، وانسخ قيمة التوكن من الأمر
   الذي يظهر (`--token eyJ...`). التوكن سر — لا تضعه في المحادثة.
4. تبويب **Public Hostnames** → **Add a public hostname**:
   - Subdomain: `nexus` (أو ما تريد)
   - Domain: نطاقك المضاف في Cloudflare
   - Service Type: `HTTP`
   - URL: `nginx:80`   ← اسم الخدمة داخل شبكة Docker Compose، وليس `localhost`.
5. احفظ. لا تحتاج إلى شهادة Origin؛ Cloudflare ينهي TLS عنده.

## ٢) املأ `.env.production`

```powershell
Copy-Item .env.production.example .env.production
notepad .env.production
```

القيم الإلزامية:

```dotenv
TUNNEL_TOKEN=<القيمة-من-الخطوة-١>
NEXUS_DOMAIN=nexus.example.com
NEXUS_CORS_ORIGINS=https://nexus.example.com
NEXUS_API_TOKEN=<أو NEXUS_JWT_SECRET users>
POSTGRES_PASSWORD=<كلمة-قوية>
NEXUS_DELIVERY_MODE=demo
```

اترك `S3_BUCKET`/`R2_BUCKET` فارغتين إن لم تكن لديك؛ سيظهر `cloud.configured=false`.

## ٣) شغّل

### على Windows (Docker Desktop)
```powershell
docker compose --env-file .env.production `
  -f deploy/docker-compose.yml `
  -f deploy/docker-compose.tunnel.yml up -d --build
docker ps --format "{{.Names}}`t{{.Status}}"
```

### على Linux / VPS
```bash
sudo bash deploy/vps/deploy.sh --domain nexus.example.com --tunnel
sudo bash deploy/vps/deploy.sh --domain nexus.example.com --tunnel --dry-run
```

السكربت يتحقق من `TUNNEL_TOKEN` ومن الأسرار، ثم يشغّل الحاويات بدون أي منفذ منشور.
لا يغيّر جدار الحماية ولا يحتاج شهادة Origin.

## ٤) تحقق

```powershell
curl.exe -s https://nexus.example.com/health
curl.exe -s https://nexus.example.com/api/v1/integrations/status
```

- الواجهة: `https://nexus.example.com/screens/index.html`
- الخصوصية: `https://nexus.example.com/legal/privacy.html`
- الشروط: `https://nexus.example.com/legal/terms.html`

إذا ظهر `502` من Cloudflare، راجع أن `cloudflared` يعمل وأن الـ Public Hostname
يُشير إلى `nginx:80` (داخل شبكة Compose) وليس إلى IP أو `localhost`.

## المقارنة مع مسار VPS

| | Tunnel | VPS + Origin Certificate |
|---|---|---|
| IP عام مطلوب | لا | نعم |
| فتح 80/443 | لا | نعم (لـ Cloudflare فقط) |
| شهادة على الخادم | لا | Cloudflare Origin |
| توفر 24/7 | يعتمد على جهازك | مضمون أكثر |
| تعقيد |- أقل | يحتاج جدار ufw |

ملاحظة: التكاملات الخارجية تبقى `demo` حتى تُضاف المفاتيح وتوافق Meta على القوالب.
