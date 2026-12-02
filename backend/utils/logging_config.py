"""Application logging.

* One configuration for the app, uvicorn and third-party loggers (stdout; optional rotating file).
* Text or JSON output, every line tagged with a request id.
* Secrets never reach the log: the *formatted* line (message + traceback) is scrubbed by pattern,
  and the actual configured secret values (JWT secret, API keys, DB password) are scrubbed literally.
"""
import contextvars
import json
import logging
import logging.handlers
import re
import sys
from datetime import datetime, timezone

from config import settings

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_REDACTED = "[REDACTED]"
_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?)(?:bearer\s+|basic\s+)?[^\s'\",;]+"), r"\1" + _REDACTED),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer " + _REDACTED),
    (re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)((?:password|passwd|pwd|secret|api[_-]?key|apikey|x-goog-api-key|access[_-]?token|refresh[_-]?token|"
                r"jwt[_-]?secret[_-]?key|supabase[_-]?key|gemini[_-]?api[_-]?key|token)['\"]?\s*[:=]\s*['\"]?)[^\s'\",;&}\]]+"), r"\1" + _REDACTED),
    (re.compile(r"([?&](?:key|api_key|apikey|token|access_token)=)[^&\s]+", re.I), r"\1" + _REDACTED),
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"sb_(?:secret|publishable)_[A-Za-z0-9_\-]+"), "[REDACTED_SUPABASE_KEY]"),
    (re.compile(r"(\b[a-z][a-z0-9+.\-]*://[^:/\s@]+:)[^@\s/]+@"), r"\1" + _REDACTED + "@"),  # scheme://user:PASSWORD@host
]
_secret_values: set[str] = set()


def register_secret(value: str | None) -> None:
    """Make `value` (and nothing shorter than 6 chars) be scrubbed literally wherever it appears."""
    if value and len(value) >= 6:
        _secret_values.add(value)


def redact(text: str) -> str:
    for secret in _secret_values:
        if secret in text:
            text = text.replace(secret, _REDACTED)
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


class _ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname, "logger": record.name, "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        extra = getattr(record, "fields", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return redact(json.dumps(payload, ensure_ascii=False, default=str))


def _database_password() -> str | None:
    m = re.match(r"^[a-z0-9+.\-]+://[^:/@]+:([^@]+)@", settings.DATABASE_URL, re.I)
    return m.group(1) if m else None


def setup_logging() -> None:
    """Idempotent: safe to call from the app module, tests and scripts."""
    for secret in (settings.JWT_SECRET_KEY.get_secret_value(), settings.GEMINI_API_KEY.get_secret_value(),
                   settings.SUPABASE_KEY.get_secret_value(), _database_password()):
        register_secret(secret)

    formatter: logging.Formatter = (
        JsonFormatter() if settings.LOG_FORMAT == "json"
        else RedactingFormatter("%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.setLevel(settings.LOG_LEVEL.upper())
    for h in list(root.handlers):
        if getattr(h, "_campusbite", False):
            root.removeHandler(h)
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if settings.LOG_FILE:
        handlers.append(logging.handlers.RotatingFileHandler(settings.LOG_FILE, maxBytes=5_000_000, backupCount=5, encoding="utf-8"))
    for h in handlers:
        h.setFormatter(formatter)
        h.addFilter(_ContextFilter())
        h._campusbite = True  # type: ignore[attr-defined]
        root.addHandler(h)

    # uvicorn: route through our handlers; we log requests ourselves (path only, no query string)
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    logging.getLogger("uvicorn.access").handlers.clear()
    logging.getLogger("uvicorn.access").propagate = False
    # chatty libraries that would otherwise log full URLs at INFO
    for name in ("httpx", "httpcore", "apscheduler.scheduler", "apscheduler.executors.default", "multipart", "PIL"):
        logging.getLogger(name).setLevel(logging.WARNING)
