/**
 * Nexus Lead & Social Suite — Live Badge + Data Binder
 * ------------------------------------------------------------
 * سكربت مستقل (بدون imports) يُضاف لأي شاشة:
 *
 *   <script src="../client-sdk/live-badge.js" defer></script>
 *
 * يقوم بأمرين:
 *  1. يعرض شارة أسفل الشاشة بحالة الخدمات الأربع (حية / غير متصلة).
 *  2. يملأ أي عنصر عليه data-live="<key>" ببيانات حقيقية من الـ API.
 *
 * المفاتيح المدعومة:
 *   proxy-total · proxy-active · proxy-ping · proxy-health · proxy-status
 *   channels-total · channels-warm · channels-sent · channels-health
 *   backup-total
 *   task-status
 */
(function () {
  "use strict";

  var isFile = location.protocol === "file:";
  var HOST = isFile ? "127.0.0.1" : (location.hostname || "127.0.0.1");
  var SCHEME = location.protocol === "https:" ? "https" : "http";
  var ENDPOINTS = Object.assign(
    {
      antiBan: location.origin,
      scraping: location.origin,
      whatsapp: location.origin,
      backup: location.origin,
    },
    window.NEXUS_ENDPOINTS || {}
  );

  var REFRESH_MS = 30000;

  /**
   * هل هذه الشاشة مربوطة فعليًا ببيانات حقيقية؟
   * يُعلَن ذلك عبر <html data-nexus-bound="true"> في الشاشات الموصولة.
   * بقية الشاشات تعرض أرقامًا تصميمية، والشارة تُصرّح بذلك بدل الإيحاء الكاذب.
   */
  var STATIC_HOST = /\.pages\.dev$/i.test(location.hostname || "");
  var BOUND = !STATIC_HOST && document.documentElement.getAttribute("data-nexus-bound") === "true";

  /* ---------------- helpers ---------------- */

  function fetchJSON(url, timeoutMs) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, timeoutMs || 5000);
    return fetch(url, { signal: controller.signal })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .finally(function () { clearTimeout(timer); });
  }

  function fmt(n) {
    return typeof n === "number" ? new Intl.NumberFormat("en-US").format(n) : String(n);
  }

  function apply(key, value) {
    var nodes = document.querySelectorAll('[data-live="' + key + '"]');
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      var suffix = el.getAttribute("data-live-suffix") || "";
      el.textContent = value + suffix;
      el.classList.add("live-bound");
    }
  }

  /* ---------------- badge ---------------- */

  var badge, dot, label;

  function buildBadge() {
    if (document.getElementById("nexus-live-badge")) return;

    badge = document.createElement("a");
    badge.id = "nexus-live-badge";
    badge.href = location.pathname.indexOf("_extras") !== -1 ? "../live.html" : "live.html";
    badge.title = BOUND
      ? "هذه الشاشة مربوطة ببيانات حقيقية من الخدمات الأربع — اضغط للوحة الحالة"
      : "الخدمات متصلة (LIVE) — لكن أرقام هذه الشاشة عرض تصميمي تجريبي غير مربوط بالـ API";
    badge.style.cssText = [
      "position:fixed",
      "left:10px",
      "bottom:88px",
      "z-index:60",
      "display:inline-flex",
      "align-items:center",
      "gap:6px",
      "padding:5px 10px",
      "border-radius:9999px",
      "font-family:'JetBrains Mono',ui-monospace,monospace",
      "font-size:10.5px",
      "font-weight:700",
      "text-decoration:none",
      "letter-spacing:.02em",
      "backdrop-filter:blur(12px)",
      "transition:opacity .2s, transform .15s",
      "opacity:.92",
    ].join(";");

    dot = document.createElement("span");
    dot.style.cssText = "width:7px;height:7px;border-radius:50%;background:#64748B;display:inline-block";

    label = document.createElement("span");
    label.textContent = "LIVE · · ·";

    badge.appendChild(dot);
    badge.appendChild(label);

    badge.addEventListener("mouseenter", function () { badge.style.opacity = "1"; });
    badge.addEventListener("mouseleave", function () { badge.style.opacity = ".92"; });

    document.body.appendChild(badge);
  }

  function paintBadge(online, total) {
    if (!badge) return;
    var ok = online === total;
    var partial = online > 0 && online < total;

    badge.style.background = ok ? "rgba(16,185,129,.14)" : partial ? "rgba(245,158,11,.14)" : "rgba(239,68,68,.14)";
    badge.style.border = "1px solid " + (ok ? "rgba(16,185,129,.45)" : partial ? "rgba(245,158,11,.45)" : "rgba(239,68,68,.45)");
    badge.style.color = ok ? "#10B981" : partial ? "#F59E0B" : "#EF4444";
    dot.style.background = badge.style.color;
    dot.style.boxShadow = "0 0 8px " + badge.style.color;
    label.textContent = "LIVE · " + online + "/" + total + (BOUND ? "" : " · تجريبي");
  }

  /* ---------------- data refresh ---------------- */

  function refresh() {
    if (STATIC_HOST) {
      if (badge) {
        badge.style.background = "rgba(245,158,11,.14)";
        badge.style.border = "1px solid rgba(245,158,11,.45)";
        badge.style.color = "#F59E0B";
        dot.style.background = "#F59E0B";
        dot.style.boxShadow = "0 0 8px #F59E0B";
        label.textContent = "STATIC · عرض تجريبي";
      }
      document.documentElement.setAttribute("data-nexus-services", "0/4");
      return;
    }

    var online = 0;

    var proxies = fetchJSON(ENDPOINTS.antiBan + "/api/v1/security/proxies/status")
      .then(function (d) {
        online++;
        var health = d.total_nodes ? (d.active_nodes / d.total_nodes) * 100 : 0;
        apply("proxy-total", fmt(d.total_nodes));
        apply("proxy-active", fmt(d.active_nodes));
        apply("proxy-ping", Math.round(d.average_ping_ms));
        apply("proxy-health", health.toFixed(1));
        apply("proxy-status", "البروكسي نشط (" + fmt(d.active_nodes) + " مشفر)");
        return d;
      })
      .catch(function () {
        apply("proxy-status", "البروكسي غير متصل");
      });

    var channels = fetchJSON(ENDPOINTS.whatsapp + "/api/v1/whatsapp/channels")
      .then(function (d) {
        online++;
        var list = d.channels || [];
        var sent = list.reduce(function (s, c) { return s + (c.sent_today || 0); }, 0);
        var health = list.reduce(function (m, c) { return Math.max(m, c.health_score || 0); }, 0);
        apply("channels-total", fmt(d.total_channels));
        apply("channels-warm", fmt(d.warm_channels_ready));
        apply("channels-sent", fmt(sent));
        apply("channels-health", health ? health.toFixed(1) : "0");
        return d;
      })
      .catch(function () {});

    var scraping = fetchJSON(ENDPOINTS.scraping + "/openapi.json", 4000)
      .then(function () { online++; })
      .catch(function () {});

    var backup = fetchJSON(ENDPOINTS.backup + "/health", 4000)
      .then(function (d) {
        online++;
        apply("backup-total", fmt(d.backups));
      })
      .catch(function () {});

    return Promise.all([proxies, channels, scraping, backup]).then(function () {
      paintBadge(online, 4);
      document.documentElement.setAttribute("data-nexus-services", online + "/4");
    });
  }

  function boot() {
    buildBadge();
    refresh();
    setInterval(refresh, REFRESH_MS);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
