import io
import logging
import re
from contextlib import contextmanager

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, SQLAlchemyError

from config import settings
from database import get_db
from main import app
from middleware.request_logging import RequestLoggingMiddleware
from tests.conftest import PASSWORD
from utils.exception_handlers import register_exception_handlers
from utils.logging_config import JsonFormatter, RedactingFormatter, _ContextFilter, redact, register_secret, setup_logging


@contextmanager
def captured_logs(fmt="text"):
    """Capture exactly what the real handlers would print (formatted + redacted), at DEBUG level."""
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(JsonFormatter() if fmt == "json" else RedactingFormatter("%(levelname)s [%(request_id)s] %(name)s: %(message)s"))
    h.addFilter(_ContextFilter())
    root = logging.getLogger()
    old = root.level
    root.addHandler(h)
    root.setLevel(logging.DEBUG)
    try:
        yield buf
    finally:
        root.removeHandler(h)
        root.setLevel(old)


# ------------------------------------------------------------------ redaction
@pytest.mark.parametrize("line,secret", [
    ("Authorization: Bearer abc.def.ghi-123456789", "abc.def.ghi-123456789"),
    ('{"authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig_abc-123"}', "eyJhbGciOiJIUzI1NiJ9"),
    ("login password=Hunter2!x failed", "Hunter2!x"),
    ('{"password": "Hunter2!x", "email": "a@b.edu"}', "Hunter2!x"),
    ("x-goog-api-key: AIzaSyA1234567890abcdefghijklmnop", "AIzaSyA1234567890abcdefghijklmnop"),
    ("GET /v1beta/models/m:generateContent?key=AIzaSyA1234567890abcdefghijklmnop", "AIzaSyA1234567890abcdefghijklmnop"),
    ("postgresql://postgres.abc:S3cretPw@aws-0.pooler.supabase.com:5432/postgres", "S3cretPw"),
    ("using sb_secret_abcDEF123_xyz here", "sb_secret_abcDEF123_xyz"),
    ("GEMINI_API_KEY=plain-key-value-12345", "plain-key-value-12345"),
    ("SUPABASE_KEY: another_secret_value", "another_secret_value"),
    ("JWT_SECRET_KEY='super-long-jwt-secret-value'", "super-long-jwt-secret-value"),
])
def test_redaction_patterns(line, secret):
    out = redact(line)
    assert secret not in out and "REDACTED" in out


def test_configured_secret_values_are_scrubbed_wherever_they_appear():
    register_secret("literal-secret-0123456789")
    assert "literal-secret-0123456789" not in redact("the value literal-secret-0123456789 leaked in a sentence")
    assert redact("nothing sensitive here") == "nothing sensitive here"
    setup_logging()
    assert settings.JWT_SECRET_KEY.get_secret_value() not in redact(f"oops {settings.JWT_SECRET_KEY.get_secret_value()}")
    assert settings.JWT_SECRET_KEY.get_secret_value() not in repr(settings) and "**********" in repr(settings.JWT_SECRET_KEY)  # SecretStr masks itself in reprs


def test_json_log_format_is_valid_json_and_redacted():
    import json
    rec = logging.LogRecord("campusbite.test", logging.ERROR, __file__, 1, "password=hunter2 happened", None, None)
    rec.request_id = "abc123"
    out = json.loads(JsonFormatter().format(rec))
    assert out["level"] == "ERROR" and out["request_id"] == "abc123" and "hunter2" not in out["message"]


# ------------------------------------------------------------------ request logging
def test_request_log_has_method_path_status_duration_and_no_query_or_secrets(client, customer):
    with captured_logs() as buf:
        r = client.get("/restaurants?q=my-private-search-term", headers=customer.headers)
        client.get("/users/me", headers=customer.headers)  # authenticated endpoint -> the log line carries the user id
        client.post("/auth/login", json={"email": "nobody@campus.edu", "password": "Sup3rSecret-Password"})
        client.get("/auth/me", headers={"Authorization": "Bearer " + customer.token[:-3] + "xyz"})
    log = buf.getvalue()
    assert re.search(r"GET /restaurants -> 200 in \d+ ms \(client", log)
    assert re.search(rf"GET /users/me -> 200 in \d+ ms \(client \S+, user {customer.id}\)", log)
    assert "my-private-search-term" not in log                      # query strings are never logged
    assert "Sup3rSecret-Password" not in log                        # nor request bodies
    assert customer.token not in log and customer.token[:30] not in log  # nor tokens
    assert settings.JWT_SECRET_KEY.get_secret_value() not in log
    assert "POST /auth/login -> 401" in log and "WARNING" in log    # 4xx logged at WARNING
    assert r.headers["x-request-id"]


def test_request_id_is_returned_propagated_and_matches_the_error_body(client):
    a, b = client.get("/restaurants"), client.get("/restaurants")
    assert a.headers["x-request-id"] != b.headers["x-request-id"]
    mine = "trace-abc-123456"
    r = client.get("/nope", headers={"X-Request-ID": mine})
    assert r.status_code == 404 and r.headers["x-request-id"] == mine and r.json()["error"]["request_id"] == mine
    r = client.get("/restaurants", headers={"X-Request-ID": "bad id with spaces & <script>"})
    assert re.fullmatch(r"[0-9a-f]{16}", r.headers["x-request-id"])  # unsafe ids are replaced, never echoed
    v = client.post("/auth/register", json={"email": "x"})
    assert v.status_code == 422 and v.json()["error"]["request_id"] == v.headers["x-request-id"]


def test_health_check_is_quiet_in_the_logs_but_informative(client):
    with captured_logs() as buf:
        j = client.get("/health").json()
    assert j["status"] == "ok" and j["version"] == app.version and j["services"]["storage"] in ("local", "supabase")
    assert "gemini_configured" in j["services"] and settings.SUPABASE_KEY.get_secret_value() not in str(j)
    assert "INFO" not in buf.getvalue()  # DEBUG only, so Render's health pings don't flood the log


def test_validation_errors_are_structured_and_never_echo_input(client):
    secret = "abcdefgh"  # a too-weak password someone typed
    r = client.post("/auth/register", json={"email": "a@campus.edu", "password": secret, "full_name": "Test Person"})
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "validation_error" and body["details"][0]["field"] == "password" and secret not in r.text
    with captured_logs() as buf:
        client.post("/auth/register", json={"email": "a@campus.edu", "password": secret, "full_name": "Test Person"})
    assert secret not in buf.getvalue() and "validation_error on password" in buf.getvalue()


def test_login_and_token_failures_never_log_credentials(client, customer):
    with captured_logs() as buf:
        client.post("/auth/login", json={"email": customer.user["email"], "password": "Wrong-Password-1"})
        client.post("/auth/login", json={"email": customer.user["email"], "password": PASSWORD})
        client.get("/auth/me", headers={"Authorization": "Bearer not.a.token"})
    log = buf.getvalue()
    assert "Wrong-Password-1" not in log and PASSWORD not in log and "not.a.token" not in log


# ------------------------------------------------------------------ database & unexpected errors (isolated app)
def failure_app():
    a = FastAPI()
    register_exception_handlers(a)
    a.add_middleware(RequestLoggingMiddleware)
    nasty = "SELECT * FROM users WHERE email='victim@campus.edu' AND hash='$2b$12$secrethash'"
    params = {"password": "hunter2", "token": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig_abc-123"}

    @a.get("/db-down")
    def db_down(): raise OperationalError(nasty, params, Exception("could not connect to server: Connection refused"))

    @a.get("/db-dup")
    def db_dup(): raise IntegrityError(nasty, params, Exception('duplicate key value violates unique constraint "uq_x"'))

    @a.get("/db-data")
    def db_data(): raise DataError(nasty, params, Exception("value too long for type character varying(10)"))

    @a.get("/db-other")
    def db_other(): raise SQLAlchemyError(nasty + " params=" + str(params))

    @a.get("/boom")
    def boom(): raise RuntimeError("kaboom password=hunter2 key=AIzaSyA1234567890abcdefghijklmnop")

    limiter = Limiter(key_func=get_remote_address, default_limits=[])
    a.state.limiter = limiter

    @a.get("/limited")
    @limiter.limit("2/minute")
    def limited(request: Request): return {"ok": True}

    return a


def test_database_and_unexpected_errors_are_mapped_logged_and_leak_nothing():
    c = TestClient(failure_app(), raise_server_exceptions=False)
    with captured_logs() as buf:
        down, dup, data, other, boom = (c.get(p) for p in ("/db-down", "/db-dup", "/db-data", "/db-other", "/boom"))
    assert (down.status_code, dup.status_code, data.status_code, other.status_code, boom.status_code) == (503, 409, 400, 500, 500)
    assert down.json()["error"]["code"] == "database_unavailable" and down.headers["retry-after"] == "5"
    assert dup.json()["error"]["code"] == "conflict" and data.json()["error"]["code"] == "invalid_data"
    assert other.json()["error"]["code"] == "database_error" and boom.json()["error"]["code"] == "internal_error"
    for r in (down, dup, data, other, boom):
        err = r.json()["error"]
        assert err["request_id"] and set(err) == {"code", "message", "details", "request_id"}
        for leaked in ("SELECT", "victim@campus.edu", "secrethash", "hunter2", "kaboom", "Traceback", "eyJhbGci", "AIzaSy"):
            assert leaked not in r.text, f"{leaked} leaked to the client"
    log = buf.getvalue()
    assert "ERROR" in log and "Database unavailable on GET /db-down" in log and "Connection refused" in log  # operators still get the cause
    assert "Traceback" in log and "RuntimeError" in log                                                     # unexpected errors keep their stack trace
    for leaked in ("victim@campus.edu", "secrethash", "hunter2", "eyJhbGciOiJIUzI1NiJ9", "AIzaSyA1234567890abcdefghijklmnop"):
        assert leaked not in log, f"{leaked} leaked into the logs"  # SQL parameters and secrets are scrubbed


def test_rate_limit_responses_are_structured_and_logged():
    c = TestClient(failure_app())
    assert [c.get("/limited").status_code for _ in range(2)] == [200, 200]
    with captured_logs() as buf:
        r = c.get("/limited")
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited" and r.json()["error"]["request_id"] and r.headers["retry-after"]
    assert "WARNING" in buf.getvalue() and "rate limited" in buf.getvalue()


def test_database_outage_on_the_real_app_returns_503(client):
    from sqlalchemy.exc import OperationalError as OpErr
    def broken():
        raise OpErr("SELECT 1", {}, Exception("server closed the connection unexpectedly"))
        yield
    app.dependency_overrides[get_db] = broken
    try:
        r = client.get("/restaurants")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable" and "SELECT" not in r.text
    assert client.get("/restaurants").status_code == 200  # recovers as soon as the DB is back


# ------------------------------------------------------------------ production configuration
def test_production_configuration_checks(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "FRONTEND_URL", "")
    errors, warnings = settings.production_problems()
    assert any("FRONTEND_URL" in e for e in errors)
    assert any("STORAGE_BACKEND=local" in w for w in warnings) and any("GEMINI_API_KEY" in w for w in warnings)
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://campusbite.example.com/")
    monkeypatch.setattr(settings, "DB_SSLMODE", "require")
    errors, warnings = settings.production_problems()
    assert errors == [] and not any("DB_SSLMODE" in w for w in warnings)
    assert settings.cors_origins_list[-1] == "https://campusbite.example.com"  # normalised, no trailing slash
    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://campusbite.example.com,http://localhost:5500")
    assert settings.cors_origins_list.count("https://campusbite.example.com") == 1  # de-duplicated
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    assert any("SUPABASE_URL" in e for e in settings.production_problems()[0])


def test_app_refuses_to_start_with_invalid_production_config(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "FRONTEND_URL", "")
    with pytest.raises(RuntimeError, match="FRONTEND_URL"):
        with TestClient(app):
            pass


def test_cors_allows_only_configured_origins(client):
    ok = client.options("/restaurants", headers={"Origin": "http://localhost:5500", "Access-Control-Request-Method": "GET"})
    bad = client.options("/restaurants", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5500" and "access-control-allow-origin" not in bad.headers


def test_row_level_security_is_enabled_on_every_table(client):
    """Supabase exposes public tables through its Data API; RLS without policies shuts that door while the
    backend (table owner) keeps working. The whole suite runs with RLS on, which proves the app is unaffected."""
    from sqlalchemy import text
    from database import Base, engine
    with engine.connect() as conn:
        rows = dict(conn.execute(text("SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'")).all())
        policies = conn.execute(text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")).scalar()
    tables = {t.name for t in Base.metadata.sorted_tables}
    assert tables <= set(rows) and all(rows[t] for t in tables), [t for t in tables if not rows.get(t)]
    assert policies == 0  # no policy = deny for non-owner roles
    assert client.get("/restaurants").status_code == 200
