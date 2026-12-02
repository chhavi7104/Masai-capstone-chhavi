/* Deployment-time settings. In development this file does nothing (the app falls back to http://localhost:8000).
   scripts/build-frontend.mjs overwrites it in the published copy with the real API URL. NEVER put secrets here:
   this file is public. (The Gemini and Supabase keys exist only on the backend.) */
window.CB_API_BASE = window.CB_API_BASE || "";
