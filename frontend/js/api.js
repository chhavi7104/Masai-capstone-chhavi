/* Thin fetch wrapper around the CampusBite REST API. */
(function () {
  const CB = (window.CB = window.CB || {});

  class ApiError extends Error {
    constructor(status, code, message, details) {
      super(message);
      this.name = "ApiError";
      this.status = status; this.code = code; this.details = details || null;
    }
  }

  async function request(method, path, opts) {
    opts = opts || {};
    const url = new URL(CB.config.API_BASE + path);
    if (opts.query) {
      Object.entries(opts.query).forEach(([k, v]) => {
        if (Array.isArray(v)) v.forEach((x) => url.searchParams.append(k, x)); // repeated params, e.g. ?status=A&status=B
        else if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
      });
    }
    const headers = {};
    const token = opts.auth === false ? null : CB.auth.getToken();
    if (token) headers.Authorization = "Bearer " + token;

    const init = { method, headers };
    if (opts.body !== undefined) { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
    if (opts.form) init.body = opts.form; // browser sets multipart boundary

    let res;
    try { res = await fetch(url.toString(), init); }
    catch (e) { throw new ApiError(0, "network", "Can't reach the server. Check your connection and try again."); }

    if (res.status === 204) return null;
    let data = null;
    try { data = await res.json(); } catch (e) { /* non-JSON body */ }

    if (!res.ok) {
      const err = (data && data.error) || {};
      // A rejected token on an authenticated call means the session is over.
      if (res.status === 401 && token) CB.auth.handleExpired();
      throw new ApiError(res.status, err.code || "http_error", err.message || "Something went wrong (" + res.status + ").", err.details);
    }
    return data;
  }

  CB.api = {
    ApiError,
    get: (path, query, opts) => request("GET", path, Object.assign({ query }, opts)),
    post: (path, body, opts) => request("POST", path, Object.assign({ body }, opts)),
    patch: (path, body, opts) => request("PATCH", path, Object.assign({ body }, opts)),
    del: (path, opts) => request("DELETE", path, opts),
    upload(path, file) {
      const form = new FormData();
      form.append("file", file);
      return request("POST", path, { form });
    },
  };
})();
