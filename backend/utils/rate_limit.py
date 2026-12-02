from slowapi import Limiter
from slowapi.util import get_remote_address

from config import settings

# Keyed by client IP. Behind a reverse proxy run uvicorn with --proxy-headers
# (and --forwarded-allow-ips) so the real client IP is used.
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[settings.RATE_LIMIT_DEFAULT],
    enabled=settings.RATE_LIMIT_ENABLED,
)
