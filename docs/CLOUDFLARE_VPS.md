# إعداد النشر خلف Cloudflare على VPS

هذا الدليل يجهّز **الجانب التقني لحجب IP الأصلي**: لا يُفتح الخادم للإنترنت مباشرة،
ولا يُقبل أي طلب على المنفذين 80/443 إلا إذا مرّ عبر Cloudflare. التنفيذ الفعلي
يتطلب منك نطاقًا وخادمًا وحساب Cloudflare؛ لا يمكن إنشاؤها من داخل المشروع.

## ما أُضيف إلى المستودع

| الملف | الوظيفة |
|---|---|
| `tools/build_origin_config.py` | يولّد `deploy/nginx-origin.conf` من `deploy/nginx.conf` |
| `deploy/nginx-origin.conf` | يقرأ IP الزائر من `CF-Connecting-IP`، ويقطع الوصول المباشر بـ `444`، ويستخدم شهادة Origin |
| `tools/fetch_cloudflare_ips.py` | يجلب نطاقات Cloudflare الرسمية إلى `deploy/vps/cloudflare-ips.txt` |
| `deploy/vps/harden-origin.sh` | يضبط ufw للسماح بـ 80/443 من نطاقات Cloudflare فقط، مع استثناء SSH لعنوانك |
| `deploy/docker-compose.prod.yml` | يفعّل إعداد الأصل، ويبقي PostgreSQL/Redis على loopback فقط |
| `.env.production.example` | كل المتغيرات المطلوبة بلا أسرار فعلية |

## ١) قبل البدء

1. اشترِ نطاقًا واجعل سجلاته (`@` و`www`) تشير إلى IP الخادم **بحالة Proxied (السحابة البرتقالية)**.
   لا تستخدم IP منزلك؛ استخدم VPS.
2. في Cloudflare: SSL/TLS → Edge Certificate → **Flexible أو Full (Strict)**.
   استخدم **Full (Strict)** مع شهادة Origin من Cloudflare نفسها (Origin Certificate).
3. أنشئ شهادة Origin لـ `nexus.example.com` و`*.nexus.example.com`، وضع الملفات في
   `deploy/certs/origin.pem` و`deploy/certs/origin.key` على الخادم. هذان الملفان مستبعدان من Git.
4. احصل على IP عام ثابت لجهازك لإدارة SSH، واكتبه في `--admin-ip` أدناه.

> ترتيب مهم: فعّل الـ proxy في DNS **قبل** تشغيل جدار الحماية، وإلا ستفقد الوصول للمنفذ 80/443.

## ٢) تجهيز الأسرار على الخادم

```bash
git clone <your-repo> nexus-lead-suite
cd nexus-lead-suite
cp .env.production.example .env.production
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # نفّذها لكل سر
```

املأ `.env.production` يدويًا:
- `NEXUS_DOMAIN` و`NEXUS_CORS_ORIGINS` باسم النطاق الفعلي (بلا `*`).
- `NEXUS_API_TOKEN` أو `NEXUS_JWT_SECRET` + `NEXUS_USERS`؛ لا تتركهما فارغين.
- `POSTGRES_PASSWORD` بكلمة قوية.
- مفاتيح Meta/Google/Twilio إن كانت متوفرة، وإلا اتركها فارغة وسيُبلّغ النظام بذلك صراحةً.

لا ترفع `.env.production` إلى Git — هو مستبعد في `.gitignore`.

## ٢ب) سكربت النشر بنقرة واحدة (اختياري)

بعد تجهيز `.env.production` وشهادة Origin، يمكن تشغيل كل الخطوات التالية بأمر واحد على VPS:

```bash
sudo bash deploy/vps/deploy.sh --domain nexus.example.com --admin-ip <IP-جهازك-لإدارة-SSH>
sudo bash deploy/vps/deploy.sh --domain nexus.example.com --admin-ip <IP-جهازك> --dry-run
```

السكربت يفحص الأسرار والشهادة قبل أي تغيير، يولّد `nginx-origin.conf`، يجلب نطاقات Cloudflare،
يطبّق جدار ufw، ثم يبني الحاويات ويتحقق من `/health` عبر النطاق. لا يطبع أي سر.
الخطوات التفصيلية أدناه تشرح ما يفعله السكربت وتسمح بتنفيذه يدويًا.

## ٣) إنشاء إعداد الأصل والجدار

```bash
python3 tools/build_origin_config.py
python3 tools/fetch_cloudflare_ips.py
sudo bash deploy/vps/harden-origin.sh --admin-ip <IP-جهازك-لإدارة-SSH>
bash deploy/vps/harden-origin.sh --dry-run --admin-ip <IP-جهازك>   # معاينة قبل التطبيق
```

`nginx-origin.conf` يرفض الطلب الذي لا يحمل `CF-Connecting-IP`، حتى `/health`.
لذلك يجب أن تفحص الصحة من خلال النطاق لا من IP الخادم:

```bash
curl -sS https://nexus.example.com/health
```

جدد نطاقات Cloudflare شهريًا أو عند إعادة بناء الخادم:

```bash
python3 tools/fetch_cloudflare_ips.py && sudo bash deploy/vps/harden-origin.sh --admin-ip <IP-جهازك>
```

## ٤) التشغيل

```bash
docker compose --env-file .env.production \
  -f deploy/docker-compose.yml \
  -f deploy/docker-compose.prod.yml up -d --build
```

المنافذ: `80` و`443` للبوابة فقط. قاعدة البيانات وRedis يرتبطان بـ `127.0.0.1` ولا يظهران للعالم.
تحقق من التركيب قبل التشغيل:

```bash
docker compose --env-file .env.production \
  -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml config
```

## ٥) التحقق بعد النشر

| الفحص | الأمر / النتيجة المتوقعة |
|---|---|
| البوابة | `curl https://nexus.example.com/health` → `200` |
| تجاوز Cloudflare | `curl -k --resolve nexus.example.com:443:<IP-الخادم> https://nexus.example.com/health` → لا استجابة (`444`) |
| الواجهة | `https://nexus.example.com/screens/index.html` |
| الخصوصية | `https://nexus.example.com/legal/privacy.html` |
| الشروط | `https://nexus.example.com/legal/terms.html` |
| حالة التكاملات | `GET /api/v1/integrations/status` على أي خدمة — قيم `configured` فقط بلا أسرار |
| النسخ السحابي | `cloud.configured=false` ما لم تُضبط `S3_BUCKET`/`R2_BUCKET` مع مفاتيح صالحة |

## ٦) التكاملات الخارجية

المحولات حقيقية وتستدعي نقاط المزوّد الفعلية، لكنها **لا تُفعّل تلقائيًا**:

- `POST /api/v1/whatsapp/campaigns/send` مع `delivery_mode=live` و`template_name`
  يرسل عبر WhatsApp Cloud API بعد موافقة Meta على الرقم والقالب. بدونه يُرفض الطلب بـ `503`.
- `GET/POST /api/v1/integrations/whatsapp/webhook` يتحقق من الرمز عند GET ومن توقيع
  `X-Hub-Signature-256` عند POST؛ الطلب غير الموقَّع يُرفض بـ `401`.
- `POST /api/v1/integrations/google/places` و`/google/search` يستدعيان Google فعليًا عند توفر المفتاح.
- `POST /api/v1/integrations/twilio/verify/start` و`/check` يستدعيان Twilio Verify فعليًا.
- الوضع الافتراضي `NEXUS_DELIVERY_MODE=demo` يغيّر حالة الحملة محليًا فقط ويضع
  `delivery_mode: demo` في كل حدث، دون أي ادعاء بإرسال حقيقي.

## ٧) حدود لا يمكن تجاوزها بالكود

- موافقة Meta على حساب Business ورقم الهاتف والقوالب، ومراجعة سياساتها: قرار بشري من جهتك.
- شهادة موثوقة واسم نطاق وسجل DNS: مطلوبة من مزوّد النطاق/Cloudflare.
- الالتزام القانوني بإرسال الرسائل وجمع البيانات: يجب مراجعة `frontend/legal/` مع مستشارك.
- لا يوجد remote لـ Git في هذا المستودع؛ اضغط الوسم `v0.1.0` إلى مستودعك أنت عند توفره.

## ٨) التراجع السريع

```bash
docker compose --env-file .env.production \
  -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml down
sudo ufw delete allow from <cidr> to any port 443 proto tcp   # عند الحاجة
```

ثم أعد تشغيل الحالة المحلية المعتادة من `README.md`.
