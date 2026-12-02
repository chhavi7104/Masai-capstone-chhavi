"""Domain exceptions. All are rendered by the centralized handlers in exception_handlers.py."""
from typing import Any


class AppException(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: Any = None, headers: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers = headers


class BadRequestError(AppException):
    status_code, code = 400, "bad_request"


class UnauthorizedError(AppException):
    status_code, code = 401, "unauthorized"

    def __init__(self, message: str = "Could not validate credentials"):
        super().__init__(message, headers={"WWW-Authenticate": "Bearer"})


class ForbiddenError(AppException):
    status_code, code = 403, "forbidden"


class NotFoundError(AppException):
    status_code, code = 404, "not_found"


class ConflictError(AppException):
    status_code, code = 409, "conflict"


class PayloadTooLargeError(AppException):
    status_code, code = 413, "payload_too_large"


class UnsupportedMediaError(AppException):
    status_code, code = 415, "unsupported_media_type"


class InvalidTransitionError(ConflictError):
    """Order status change that the lifecycle rules don't allow from the current status."""
    code = "invalid_transition"


class CartConflictError(ConflictError):
    """Adding an item from a different restaurant than the one already in the cart."""
    code = "cart_restaurant_conflict"


class PriceChangedError(ConflictError):
    """Totals shown to the customer no longer match what the server computes."""
    code = "price_changed"


class ItemUnavailableError(ConflictError):
    code = "item_unavailable"


class StorageUnavailableError(AppException):
    """The image storage service (Supabase Storage) failed or timed out."""
    status_code, code = 502, "storage_unavailable"
