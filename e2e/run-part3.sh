#!/usr/bin/env bash
# Production rehearsal + Part 3 browser tests.
#  * starts fake Gemini / Supabase Storage services you can steer from the test
#  * starts the backend with the EXACT startCommand from render.yaml, ENVIRONMENT=production
#  * builds the frontend with scripts/build-frontend.mjs and serves dist/ on a DIFFERENT origin (real CORS)
#  * runs e2e-part3.mjs
# Needs: PostgreSQL reachable with the DATABASE_URL below (a throw-away database!), python deps, node deps (cd e2e && npm i).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export FAKE_DIR=/tmp/campusbite-fakes; mkdir -p "$FAKE_DIR"; echo ok > "$FAKE_DIR/gemini_mode"; echo 0 > "$FAKE_DIR/supabase_fail"
LOG=/tmp/campusbite-rehearsal.log; rm -f "$LOG"
SB_KEY="sb_secret_rehearsal_key_000111"; GEM_KEY="rehearsal-gemini-key-0123456789abcdef"; JWT="rehearsal-jwt-secret-$(head -c 24 /dev/urandom | base64 | tr -d '/+=' )-0123456789"
DB_URL="${REHEARSAL_DATABASE_URL:-postgresql://campusbite:campusbite_pw@localhost:5432/campusbite}"
PIDS=()
cleanup() { for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; }
trap cleanup EXIT

# fresh database
PGPASSWORD="${PGPASSWORD:-campusbite_pw}" psql -q -h localhost -U campusbite -d campusbite -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" >/dev/null 2>&1

(cd "$ROOT/backend" && python tests/run_fake_services.py 9100 9101 "$SB_KEY") & PIDS+=($!)

# the start command is read from render.yaml, so the rehearsal runs what Render would run
START_CMD=$(python3 -c "import yaml;print(yaml.safe_load(open('$ROOT/render.yaml'))['services'][0]['startCommand'])")
START_CMD="${START_CMD//\$PORT/8000}"
echo ">> backend start command (from render.yaml): $START_CMD"
(cd "$ROOT/backend" && env -i PATH="$PATH" HOME="$HOME" \
  ENVIRONMENT=production DATABASE_URL="$DB_URL" DB_SSLMODE="${DB_SSLMODE:-prefer}" JWT_SECRET_KEY="$JWT" \
  FRONTEND_URL=http://localhost:5600 CORS_ORIGINS="" \
  STORAGE_BACKEND=supabase SUPABASE_URL=http://127.0.0.1:9101 SUPABASE_KEY="$SB_KEY" SUPABASE_BUCKET=campusbite-images \
  GEMINI_API_KEY="$GEM_KEY" GEMINI_API_BASE_URL=http://127.0.0.1:9100 GEMINI_MODEL=fake-model INSIGHTS_ERROR_BACKOFF_SECONDS=3 \
  REMINDERS_ENABLED=true REMINDER_CHECK_INTERVAL_SECONDS=2 REMINDER_AFTER_MINUTES=10 \
  LOG_FORMAT=json LOG_FILE="$LOG" LOG_LEVEL=INFO \
  RATE_LIMIT_DEFAULT=5000/minute RATE_LIMIT_REGISTER=300/minute RATE_LIMIT_UPLOAD=300/minute RATE_LIMIT_INSIGHTS=300/minute RATE_LIMIT_LOGIN=300/minute \
  bash -c "$START_CMD" > /tmp/campusbite-api.out 2>&1) & PIDS+=($!)

(cd "$ROOT" && API_URL=http://localhost:8000 EXTRA_IMG_SRC="http://127.0.0.1:9101" node scripts/build-frontend.mjs --allow-http --out /tmp/campusbite-dist) || exit 2
(cd /tmp/campusbite-dist && python3 -m http.server 5600 >/dev/null 2>&1) & PIDS+=($!)

for i in $(seq 1 40); do curl -s localhost:8000/health | grep -q '"ok"' && break; sleep 0.5; done
curl -s localhost:8000/health || { echo "backend did not start:"; tail -30 /tmp/campusbite-api.out; exit 3; }; echo

cd "$ROOT/e2e" && \
  FE_URL=http://localhost:5600 API_URL=http://localhost:8000 FAKE_DIR="$FAKE_DIR" API_LOG="$LOG" FAKE_SUPABASE_URL=http://127.0.0.1:9101 \
  SECRETS_TO_CHECK="$SB_KEY,$GEM_KEY,$JWT" DIST_DIR=/tmp/campusbite-dist DB_NAME=campusbite node e2e-part3.mjs
RC=$?
exit $RC
