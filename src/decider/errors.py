"""The one error type a caller can get, and what it means over HTTP."""

from __future__ import annotations


class ApiError(Exception):
    """``code`` is a fixed word, logged and counted. ``message`` is for the caller only, never logged."""

    def __init__(self, status: int, code: str, message: str, retry_after: float | None = None):
        super().__init__(code)
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after


def invalid(message: str) -> ApiError:
    return ApiError(422, "invalid_request", message)


def no_answer(message: str) -> ApiError:
    return ApiError(502, "no_answer", message)
