/**
 * Nexus browser authentication helper.
 *
 * Loaded before every screen script. It:
 *   1. reads an access token from ?access_token= or sessionStorage,
 *   2. adds "Authorization: Bearer <token>" to same-origin /api/ fetches,
 *   3. wraps WebSocket so the short-lived ticket (or access token) is added,
 *   4. shows a login panel only when the API answers 401.
 *
 * With no token and no server-side enforcement the screens behave exactly as
 * before. Tokens are never written to localStorage or the console.
 */
(function () {
  "use strict";

  var STORAGE_KEY = "nexus.access_token";
  var TICKET_REFRESH_MS = 45000;
  var TOKEN = "";
  var tickets = Object.create(null);
  var loginShown = false;

  try {
    var params = new URLSearchParams(window.location.search);
    var fromUrl = params.get("access_token");
    if (fromUrl) {
      TOKEN = fromUrl;
      params.delete("access_token");
      try { sessionStorage.setItem(STORAGE_KEY, TOKEN); } catch (e) {}
      var clean = window.location.pathname + (params.toString() ? "?" + params.toString() : "") + window.location.hash;
      window.history.replaceState(null, "", clean);
    } else {
      TOKEN = sessionStorage.getItem(STORAGE_KEY) || "";
    }
  } catch (e) {
    TOKEN = "";
  }

  window.NEXUS_API_TOKEN = TOKEN;

  function setToken(token) {
    TOKEN = token || "";
    window.NEXUS_API_TOKEN = TOKEN;
    try {
      if (TOKEN) sessionStorage.setItem(STORAGE_KEY, TOKEN);
      else sessionStorage.removeItem(STORAGE_KEY);
    } catch (e) {}
    refreshTickets();
  }

  function clearToken() {
    setToken("");
  }

  function isSameApi(url) {
    if (typeof url !== "string") return false;
    if (url.indexOf("/api/") === 0) return true;
    return url.indexOf(window.location.origin + "/api/") === 0;
  }

  function scopeFor(pathname) {
    return pathname.indexOf("security-events") >= 0 ? "security-events" : "live-feed";
  }

  function refreshTickets() {
    if (!TOKEN) {
      tickets = Object.create(null);
      return Promise.resolve();
    }
    var scopes = ["live-feed", "security-events"];
    return Promise.all(scopes.map(function (scope) {
      return fetch("/api/v1/auth/ws-ticket", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + TOKEN },
        body: JSON.stringify({ scope: scope }),
      }).then(function (res) {
        if (!res.ok) return null;
        return res.json().then(function (data) {
          if (data && data.ticket) {
            tickets[scope] = { value: data.ticket, expires: Date.now() + (data.expires_in || 60) * 1000 };
          } else {
            tickets[scope] = { value: "", expires: Date.now() + TICKET_REFRESH_MS };
          }
        });
      }).catch(function () {});
    })).then(function () {});
  }

  function ticketFor(pathname) {
    var scope = scopeFor(pathname);
    var item = tickets[scope];
    if (!item || !item.value || item.expires <= Date.now()) return "";
    return item.value;
  }

  /* ------------------------------------------------------------------ */
  /* fetch wrapper                                                       */
  /* ------------------------------------------------------------------ */
  var nativeFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    var url = typeof input === "string" ? input : (input && input.url) || "";
    if (TOKEN && isSameApi(url)) {
      init = init ? Object.assign({}, init) : {};
      try {
        var headers = new Headers(init.headers || (typeof input !== "string" ? input.headers : undefined));
        if (!headers.has("Authorization")) headers.set("Authorization", "Bearer " + TOKEN);
        init.headers = headers;
      } catch (e) {}
    }
    return nativeFetch(input, init).then(function (response) {
      if (response.status === 401) {
        if (TOKEN) {
          clearToken();
          showLogin("انتهت الجلسة أو الرمز غير صالح. سجّل الدخول من جديد.");
        } else {
          showLogin("هذه الخدمة تتطلب رمز دخول.");
        }
      }
      return response;
    });
  };

  /* ------------------------------------------------------------------ */
  /* WebSocket wrapper                                                   */
  /* ------------------------------------------------------------------ */
  var NativeWebSocket = window.WebSocket;
  function NexusWebSocket(url, protocols) {
    try {
      var parsed = new URL(url, window.location.href);
      if (parsed.pathname.indexOf("/ws/") === 0 && TOKEN) {
        var ticket = ticketFor(parsed.pathname);
        if (ticket) parsed.searchParams.set("ticket", ticket);
        else parsed.searchParams.set("access_token", TOKEN);
        url = parsed.toString();
      }
    } catch (e) {}
    return protocols === undefined ? new NativeWebSocket(url) : new NativeWebSocket(url, protocols);
  }
  NexusWebSocket.CONNECTING = 0;
  NexusWebSocket.OPEN = 1;
  NexusWebSocket.CLOSING = 2;
  NexusWebSocket.CLOSED = 3;
  NexusWebSocket.prototype = NativeWebSocket.prototype;
  window.WebSocket = NexusWebSocket;

  /* ------------------------------------------------------------------ */
  /* login panel (only on demand)                                        */
  /* ------------------------------------------------------------------ */
  function showLogin(message) {
    if (loginShown || !document.body) return;
    loginShown = true;
    var overlay = document.createElement("div");
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.style.cssText = "position:fixed;inset:0;z-index:99999;background:rgba(6,10,18,.82);display:flex;align-items:center;justify-content:center;font-family:system-ui,sans-serif";
    overlay.innerHTML =
      '<form style="width:min(92vw,380px);background:#0e1626;border:1px solid #1f3a5f;border-radius:16px;padding:24px;color:#e6eefc;box-shadow:0 24px 60px rgba(0,0,0,.5)">' +
      '<h2 style="margin:0 0 6px;font-size:18px">دخول Nexus</h2>' +
      '<p style="margin:0 0 16px;color:#9fb3cf;font-size:13px;line-height:1.6">' + (message || "") + "</p>" +
      '<label style="display:block;font-size:12px;margin-bottom:6px;color:#9fb3cf">المستخدم</label>' +
      '<input name="username" autocomplete="username" style="width:100%;box-sizing:border-box;margin-bottom:12px;padding:10px;border-radius:8px;border:1px solid #274566;background:#0a1220;color:#e6eefc" />' +
      '<label style="display:block;font-size:12px;margin-bottom:6px;color:#9fb3cf">كلمة المرور أو الرمز الثابت</label>' +
      '<input name="password" type="password" autocomplete="current-password" style="width:100%;box-sizing:border-box;margin-bottom:14px;padding:10px;border-radius:8px;border:1px solid #274566;background:#0a1220;color:#e6eefc" />' +
      '<p data-error style="display:none;color:#ff8a8a;font-size:12px;margin:0 0 10px"></p>' +
      '<button type="submit" style="width:100%;padding:11px;border:0;border-radius:8px;background:#2f81f7;color:#fff;font-weight:600;cursor:pointer">دخول</button>' +
      '<p style="margin:12px 0 0;color:#6f86a6;font-size:11px;line-height:1.6">المصادقة اختيارية في التشغيل المحلي. لا تُرسل الرمز إلى أي جهة خارجية.</p>' +
      "</form>";
    document.body.appendChild(overlay);
    var form = overlay.querySelector("form");
    var error = overlay.querySelector("[data-error]");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var username = form.username.value.trim();
      var password = form.password.value;
      error.style.display = "none";
      fetch("/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: username, password: password }),
      }).then(function (res) {
        if (res.ok) return res.json().then(function (data) {
          setToken(data.access_token);
          window.location.reload();
        });
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (res.status === 503 && password) {
            // Static-token mode: use the pasted value directly.
            setToken(password);
            window.location.reload();
            return;
          }
          throw new Error((data && data.detail) || "فشل تسجيل الدخول");
        });
      }).catch(function (err) {
        error.textContent = err.message || "فشل تسجيل الدخول";
        error.style.display = "block";
      });
    });
  }

  window.NexusAuth = {
    get token() { return TOKEN; },
    setToken: setToken,
    clearToken: clearToken,
    showLogin: showLogin,
    refreshTickets: refreshTickets,
    authHeaders: function (extra) {
      var headers = extra || {};
      if (TOKEN) headers.Authorization = "Bearer " + TOKEN;
      return headers;
    },
  };

  // Warm the ticket cache and keep it fresh for long-lived dashboards.
  if (TOKEN) {
    refreshTickets();
    window.setInterval(refreshTickets, TICKET_REFRESH_MS);
  }
})();
