/* Session handling. The JWT lives in localStorage with an expiry timestamp.
   Trade-off: localStorage is readable by any script on the page, so the app escapes all
   dynamic output and ships a strict CSP. For stricter setups, move to an HttpOnly cookie. */
(function () {
  const CB = (window.CB = window.CB || {});
  const KEY = () => CB.config.SESSION_KEY;

  function read() {
    try {
      const s = JSON.parse(localStorage.getItem(KEY()) || "null");
      if (!s || !s.token || !s.user || !(s.expires_at > Date.now())) return null;
      return s;
    } catch (e) { return null; }
  }
  function clear() { try { localStorage.removeItem(KEY()); } catch (e) { /* ignore */ } }

  const ROLE_HOME = {
    CUSTOMER: "dashboard.html",
    RESTAURANT_OWNER: "owner-dashboard.html",
    DELIVERY_PARTNER: "delivery-dashboard.html",
    ADMIN: "profile.html",
  };

  const auth = {
    getSession() {
      const s = read();
      if (!s) clear(); // drop expired/corrupt sessions
      return s;
    },
    getToken() { const s = read(); return s ? s.token : null; },
    getUser() { const s = read(); return s ? s.user : null; },
    isLoggedIn() { return !!read(); },
    homeFor(role) { return ROLE_HOME[role] || "index.html"; },

    saveSession(tokenResponse) {
      localStorage.setItem(KEY(), JSON.stringify({
        token: tokenResponse.access_token,
        user: tokenResponse.user,
        expires_at: Date.now() + tokenResponse.expires_in * 1000,
      }));
    },
    updateUser(user) {
      const s = read();
      if (s) { s.user = user; localStorage.setItem(KEY(), JSON.stringify(s)); }
    },

    async login(email, password) {
      const res = await CB.api.post("/auth/login", { email, password }, { auth: false });
      auth.saveSession(res);
      return res.user;
    },
    async register(payload) {
      const res = await CB.api.post("/auth/register", payload, { auth: false });
      auth.saveSession(res);
      return res.user;
    },

    /** Clear the session locally (the source of truth), tell the server best-effort, then leave. */
    logout(opts) {
      const token = auth.getToken();
      clear();
      if (token) {
        fetch(CB.config.API_BASE + "/auth/logout", { method: "POST", headers: { Authorization: "Bearer " + token } }).catch(() => {});
      }
      if (!opts || opts.redirect !== false) window.location.href = "login.html?loggedout=1";
    },

    /** Called by the API client when the server rejects our token. */
    handleExpired() {
      if (!read()) return;
      clear();
      const here = location.pathname.split("/").pop() + location.search;
      window.location.href = "login.html?expired=1&next=" + encodeURIComponent(here);
    },

    /** Route guard. Returns the user, or null after redirecting. */
    require(roles) {
      const s = auth.getSession();
      if (!s) {
        const here = location.pathname.split("/").pop() + location.search;
        window.location.href = "login.html?next=" + encodeURIComponent(here);
        return null;
      }
      if (roles && !roles.includes(s.user.role)) {
        sessionStorage.setItem("campusbite.flash", JSON.stringify({ type: "error", msg: "That page isn't available for your account type." }));
        window.location.href = auth.homeFor(s.user.role);
        return null;
      }
      return s.user;
    },

    /** Only allow same-site relative page names as post-login targets (prevents open redirects). */
    safeNext(next) {
      return typeof next === "string" && /^[a-z0-9-]+\.html(\?[A-Za-z0-9=&%_.-]*)?$/i.test(next) ? next : null;
    },
  };

  CB.auth = auth;

  // Keep tabs in sync: logging out in one tab logs out the others.
  window.addEventListener("storage", (e) => {
    if (e.key === KEY() && !e.newValue) window.location.reload();
  });
})();
