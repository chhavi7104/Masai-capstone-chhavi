/* Public, non-secret configuration. Never put API keys or secrets in frontend code.
   Change API_BASE to your deployed backend URL (and update the CSP <meta> tag in each page). */
window.CB = window.CB || {};
CB.config = {
  API_BASE: (window.CB_API_BASE || "https://masai-capstone-chhavi.onrender.com").replace(/\/$/, ""),
  SESSION_KEY: "campusbite.session",
  PAGE_SIZE: 12,
};
