/**
 * Cloudflare Pages advanced-mode worker.
 *
 * The suite is a local FastAPI + Docker application; on Pages we serve the
 * Stitch screens as a STATIC design preview only. This worker:
 *   1. redirects / to the screen index,
 *   2. injects a dismissible banner that says the preview is not live,
 *   3. leaves assets and API 404s untouched (no fake data is produced).
 */
const BANNER_ID = "nexus-static-demo";

const BANNER = `
<div id="${BANNER_ID}" role="status" style="position:fixed;top:8px;left:50%;transform:translateX(-50%);z-index:99998;max-width:calc(100vw - 24px);display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:9999px;background:rgba(146,64,14,.92);border:1px solid rgba(251,191,36,.55);color:#fef3c7;font-family:system-ui,sans-serif;font-size:11px;font-weight:700;line-height:1.4;box-shadow:0 8px 24px rgba(0,0,0,.45);backdrop-filter:blur(8px)">
  <span aria-hidden="true">⚠️</span>
  <span>عرض ثابت على Pages — الأرقام تصميمية ولا يوجد API حي</span>
  <button type="button" aria-label="إغلاق" onclick="this.parentElement.remove()" style="border:0;background:transparent;color:inherit;font-size:14px;cursor:pointer;padding:0 2px">×</button>
</div>`;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/" || url.pathname === "/screens/index.html") {
      return Response.redirect(new URL("/screens/", url).toString(), 302);
    }

    const response = await env.ASSETS.fetch(request);
    const type = response.headers.get("content-type") || "";

    if (!type.includes("text/html")) return response;

    let html = await response.text();

    // The index advertises a live API. On Pages there is no backend, so make
    // that explicit instead of leaving a false claim above the static screens.
    html = html
      .replace("● 17/17 مربوطة بالـ API", "● عرض ثابت — بدون API")
      .replace("0 عرض تصميمي", "عرض تصميمي فقط")
      .replace(
        "منها <strong>17 مربوطة ببيانات حقيقية</strong> من الخدمات الأربع",
        "نسخة تصميمية ثابتة بدون بيانات حية"
      )
      .replace("لوحة الحالة الحية — متصلة بالـ API", "لوحة الحالة — غير متاحة في العرض الثابت")
      .replace("● LIVE", "STATIC");

    if (!html.includes(`id="${BANNER_ID}"`)) {
      html = html.replace(/<body([^>]*)>/i, `<body$1>${BANNER}`);
    }

    const headers = new Headers(response.headers);
    headers.delete("content-length");
    headers.delete("content-encoding");

    return new Response(html, {
      status: response.status,
      statusText: response.statusText,
      headers,
    });
  },
};
