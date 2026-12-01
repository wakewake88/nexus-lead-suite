/**
 * Nexus Lead & Social Suite — REST API Client
 * ------------------------------------------------------------
 * عميل موحّد للخدمات الثلاث مع مهلة زمنية ومعالجة أخطاء موحّدة.
 *
 * الاستخدام:
 *   import { api } from "../client-sdk/nexus-api.js";
 *   const status = await api.antiBan.proxies();
 *
 * لتغيير العناوين (مثلاً خلف Nginx):
 *   window.NEXUS_ENDPOINTS = { antiBan: "/api/v1/anti-ban", ... };
 */

const HOST = typeof location !== "undefined" && location.hostname ? location.hostname : "127.0.0.1";
const SCHEME = typeof location !== "undefined" && location.protocol === "https:" ? "https" : "http";

// Optional bearer token. Read per request so auth.js can set it after this
// module loads. Services enforce it only when NEXUS_API_TOKEN / NEXUS_JWT_SECRET
// is set on the server; otherwise the calls stay open for local/demo use.
function currentToken() {
  return (typeof globalThis !== "undefined" && globalThis.NEXUS_API_TOKEN) || "";
}

export function setAccessToken(token) {
  const value = token || "";
  if (typeof globalThis !== "undefined") globalThis.NEXUS_API_TOKEN = value;
}

// When the page is served by the Nginx gateway, use same-origin paths. Keep the
// per-service ports only for pages opened directly from disk.
const SERVED = typeof location !== "undefined" && /^https?:$/.test(location.protocol);

export const DEFAULT_ENDPOINTS = SERVED
  ? { antiBan: "", scraping: "", whatsapp: "", backup: "" }
  : {
      antiBan: `${SCHEME}://${HOST}:8001`,
      scraping: `${SCHEME}://${HOST}:8002`,
      whatsapp: `${SCHEME}://${HOST}:8003`,
      backup: `${SCHEME}://${HOST}:8004`,
    };

export function resolveEndpoints() {
  return { ...DEFAULT_ENDPOINTS, ...(globalThis.NEXUS_ENDPOINTS || {}) };
}

export class ApiError extends Error {
  constructor(message, { status, url, body } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.url = url;
    this.body = body;
  }
}

async function request(baseUrl, path, { method = "GET", body, timeout = 8000, signal } = {}) {
  const url = `${baseUrl}${path}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);

  if (signal) {
    signal.addEventListener("abort", () => controller.abort(), { once: true });
  }

  try {
    const headers = {};
    if (body) headers["Content-Type"] = "application/json";
    const token = currentToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const res = await fetch(url, {
      method,
      headers: Object.keys(headers).length ? headers : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = text;
    }

    if (!res.ok) {
      const detail = data && typeof data === "object" ? data.detail || data.message : data;
      throw new ApiError(detail || `HTTP ${res.status}`, { status: res.status, url, body: data });
    }

    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err.name === "AbortError") {
      throw new ApiError(`انتهت المهلة (${timeout}ms) — ${url}`, { url });
    }
    throw new ApiError(`تعذّر الاتصال بالخدمة — ${url}`, { url });
  } finally {
    clearTimeout(timer);
  }
}

function createService(baseKey, endpoints) {
  const base = () => endpoints[baseKey];
  return {
    get baseUrl() {
      return base();
    },
    health: () => request(base(), "/health"),
    raw: (path, opts) => request(base(), path, opts),
  };
}

export function createApi(overrides = {}) {
  const endpoints = { ...resolveEndpoints(), ...overrides };

  return {
    endpoints,

    /* ---------------- Anti-Ban & Proxy Gateway (8001) ---------------- */
    antiBan: {
      ...createService("antiBan", endpoints),

      /** حالة كل عُقد البروكسي */
      proxies: () => request(endpoints.antiBan, "/api/v1/security/proxies/status"),

      /** تدوير عنوان IP: عقدة محددة أو التالي في الدور */
      rotateIp: (nodeId) =>
        nodeId
          ? request(endpoints.antiBan, `/api/v1/security/proxies/${encodeURIComponent(nodeId)}/rotate`, {
              method: "POST",
            })
          : request(endpoints.antiBan, "/api/v1/security/rotate-ip", { method: "POST" }),

      /** قائمة الحسابات المُدارة + إحصاءات */
      accounts: () => request(endpoints.antiBan, "/api/v1/accounts/"),

      /** حساب واحد بالمعرّف */
      account: (accountId) =>
        request(endpoints.antiBan, `/api/v1/accounts/${encodeURIComponent(accountId)}`),

      /** أحداث الأمان الحقيقية (تدوير/فشل بروكسي/حظر) */
      events: (limit = 50) =>
        request(endpoints.antiBan, `/api/v1/security/events?limit=${encodeURIComponent(limit)}`),

      /** ربط حساب ببروكسي */
      linkAccount: (payload) =>
        request(endpoints.antiBan, "/api/v1/accounts/", { method: "POST", body: payload }),

      /** فحص صلاحية حساب (بروكسي + 2FA + عمر الجلسة) */
      checkAccount: (accountId) =>
        request(endpoints.antiBan, `/api/v1/accounts/${encodeURIComponent(accountId)}/check`, {
          method: "POST",
        }),

      /** رمز TOTP لحظي لحساب مربوط */
      accountTotp: (accountId) =>
        request(endpoints.antiBan, `/api/v1/accounts/${encodeURIComponent(accountId)}/totp`),

      /** حذف حساب من السجل */
      removeAccount: (accountId) =>
        request(endpoints.antiBan, `/api/v1/accounts/${encodeURIComponent(accountId)}`, {
          method: "DELETE",
        }),

      /** توليد كود من مفتاح TOTP خام */
      generateTotp: (totpSecret) =>
        request(endpoints.antiBan, "/api/v1/security/totp/generate", {
          method: "POST",
          body: { totp_secret: totpSecret },
        }),
    },

    /* ---------------- Scraping Engine (8002) ---------------- */
    scraping: {
      ...createService("scraping", endpoints),

      /** بدء مهمة سحب B2B — يرجع task_id */
      startB2B: (payload) =>
        request(endpoints.scraping, "/api/v1/scraper/b2b/start", { method: "POST", body: payload }),

      /** قائمة مهام السحب */
      tasks: (limit = 20) =>
        request(endpoints.scraping, `/api/v1/tasks?limit=${encodeURIComponent(limit)}`),

      /** حالة مهمة */
      taskStatus: (taskId) => request(endpoints.scraping, `/api/v1/tasks/${taskId}/status`),

      pauseTask: (taskId) => request(endpoints.scraping, `/api/v1/tasks/${taskId}/pause`, { method: "POST" }),
      resumeTask: (taskId) => request(endpoints.scraping, `/api/v1/tasks/${taskId}/resume`, { method: "POST" }),
      boostTask: (taskId) => request(endpoints.scraping, `/api/v1/tasks/${taskId}/boost`, { method: "POST" }),

      /** رابط تحميل النتائج كـ XLSX */
      exportResultsUrl: (taskId) =>
        `${endpoints.scraping}/api/v1/scraper/b2b/results${taskId ? `?task_id=${encodeURIComponent(taskId)}` : ""}`,
    },

    /* ---------------- WhatsApp & Farm (8003) ---------------- */
    whatsapp: {
      ...createService("whatsapp", endpoints),

      /** قنوات الواتساب وحالتها */
      channels: () => request(endpoints.whatsapp, "/api/v1/whatsapp/channels"),

      /** فحص/تصفية قائمة أرقام */
      validateBulk: (phones) =>
        request(endpoints.whatsapp, "/api/v1/whatsapp/validate-bulk", {
          method: "POST",
          body: { phone_numbers: phones },
        }),

      /** إنشاء وإرسال حملة */
      sendCampaign: (payload) =>
        request(endpoints.whatsapp, "/api/v1/whatsapp/campaigns/send", { method: "POST", body: payload }),

      /** قائمة الحملات + إحصاءات */
      campaigns: (limit = 20) =>
        request(endpoints.whatsapp, `/api/v1/whatsapp/campaigns?limit=${encodeURIComponent(limit)}`),

      /** حملة واحدة */
      campaign: (campaignId) =>
        request(endpoints.whatsapp, `/api/v1/whatsapp/campaigns/${encodeURIComponent(campaignId)}`),

      /** إيقاف حملة مؤقتًا */
      pauseCampaign: (campaignId) =>
        request(endpoints.whatsapp, `/api/v1/whatsapp/campaigns/${encodeURIComponent(campaignId)}/pause`, {
          method: "POST",
        }),

      /** استئناف حملة موقوفة */
      resumeCampaign: (campaignId) =>
        request(endpoints.whatsapp, `/api/v1/whatsapp/campaigns/${encodeURIComponent(campaignId)}/resume`, {
          method: "POST",
        }),

      /** مهام المزرعة */
      farmTasks: (limit = 20) =>
        request(endpoints.whatsapp, `/api/v1/farm/tasks?limit=${encodeURIComponent(limit)}`),

      /** مهمة مزرعة واحدة */
      farmTask: (taskId) =>
        request(endpoints.whatsapp, `/api/v1/farm/tasks/${encodeURIComponent(taskId)}`),

      /** بدء مهمة مزرعة/سناتشر */
      startSnatcher: (payload) =>
        request(endpoints.whatsapp, "/api/v1/farm/snatcher/start", { method: "POST", body: payload }),
    },

    /* ---------------- Backup & DR (8004) ---------------- */
    backup: {
      ...createService("backup", endpoints),

      /** قائمة النسخ + الإحصاءات (يحتوي stats.last_drill) */
      list: (limit = 50) => request(endpoints.backup, `/api/v1/backups?limit=${limit}`),

      /** إنشاء نسخة فعلية على القرص */
      create: (kind = "manual") =>
        request(endpoints.backup, `/api/v1/backups?kind=${encodeURIComponent(kind)}`, {
          method: "POST",
          timeout: 300000,
        }),

      /** التحقق من البصمات */
      verify: (id) =>
        request(endpoints.backup, `/api/v1/backups/${encodeURIComponent(id)}/verify`, {
          method: "POST",
          timeout: 180000,
        }),

      /** استرجاع معزول (Sandbox) */
      restore: (id) =>
        request(endpoints.backup, `/api/v1/backups/${encodeURIComponent(id)}/restore`, {
          method: "POST",
          timeout: 300000,
        }),

      /** حذف نسخة */
      remove: (id) =>
        request(endpoints.backup, `/api/v1/backups/${encodeURIComponent(id)}`, { method: "DELETE" }),

      /** رابط التنزيل المباشر */
      downloadUrl: (id) =>
        `${endpoints.backup}/api/v1/backups/${encodeURIComponent(id)}/download`,

      /** تدريب كوارث حقيقي (إنشاء → تحقق → استرجاع) */
      drill: () =>
        request(endpoints.backup, "/api/v1/dr/drill", { method: "POST", timeout: 300000 }),

      /** فحص المزوّدين والقرص */
      sync: () => request(endpoints.backup, "/api/v1/dr/sync", { method: "POST", timeout: 60000 }),

      getSchedule: () => request(endpoints.backup, "/api/v1/dr/schedule"),

      setSchedule: (enabled, hour = 3) =>
        request(endpoints.backup, "/api/v1/dr/schedule", {
          method: "POST",
          body: { enabled, hour },
        }),
    },

    /* ---------------- Live WebSocket Feed ---------------- */
    liveFeedUrl() {
      const proto = SCHEME === "https" ? "wss" : "ws";
      return `${proto}://${HOST}:8003/ws/v1/live-feed`;
    },
  };
}

export const api = createApi();
export default api;
