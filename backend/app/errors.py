from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """Error rendered as ``{"error": {"code", "message", ...extra}}``."""

    def __init__(self, status: int, code: str, message: str, *, retry_after: int | None = None,
                 **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after
        self.extra = extra


GENERIC_LOGIN_FAILURE = "The username/email or password is incorrect."
GENERIC_THROTTLED = "Too many attempts. Please wait before trying again."


def invalid_credentials() -> ApiError:
    return ApiError(401, "invalid_credentials", GENERIC_LOGIN_FAILURE)


def throttled(retry_after: int, message: str = GENERIC_THROTTLED) -> ApiError:
    return ApiError(429, "rate_limited", message, retry_after=retry_after)
