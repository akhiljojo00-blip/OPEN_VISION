"""core/personal_intelligence/errors.py — Typed error hierarchy (never contains secrets)."""
from __future__ import annotations


class PIError(Exception):
    """Base error for Personal Intelligence operations."""

    def __init__(self, message: str, *, service: str = "", code: str = "pi_error") -> None:
        super().__init__(message)
        self.service = service
        self.code = code


class CredentialMissingError(PIError):
    def __init__(self, service: str, message: str = "") -> None:
        super().__init__(
            message or f"{service} is not connected (credentials missing).",
            service=service,
            code="credential_missing",
        )


class CredentialExpiredError(PIError):
    def __init__(self, service: str, message: str = "") -> None:
        super().__init__(
            message or f"{service} credentials have expired. Reconnect to refresh access.",
            service=service,
            code="credential_expired",
        )


class CredentialRevokedError(PIError):
    def __init__(self, service: str, message: str = "") -> None:
        super().__init__(
            message or f"{service} access was revoked or unauthorized. Please reconnect.",
            service=service,
            code="credential_revoked",
        )


class ServiceDisconnectedError(PIError):
    def __init__(self, service: str, message: str = "") -> None:
        super().__init__(
            message or f"{service} is disconnected.",
            service=service,
            code="service_disconnected",
        )


class RateLimitError(PIError):
    def __init__(self, service: str, retry_after_s: float = 0.0, message: str = "") -> None:
        super().__init__(
            message or f"{service} rate limit reached. Try again later.",
            service=service,
            code="rate_limited",
        )
        self.retry_after_s = max(0.0, float(retry_after_s or 0.0))


class APITimeoutError(PIError):
    def __init__(self, service: str, message: str = "") -> None:
        super().__init__(
            message or f"{service} request timed out.",
            service=service,
            code="timeout",
        )


class MalformedResponseError(PIError):
    def __init__(self, service: str, message: str = "") -> None:
        super().__init__(
            message or f"{service} returned an unexpected response format.",
            service=service,
            code="malformed_response",
        )


class ReadOnlyViolationError(PIError):
    def __init__(self, service: str, operation: str = "") -> None:
        super().__init__(
            f"Write operation {operation!r} is disabled: {service} is strictly read-only.",
            service=service,
            code="read_only_violation",
        )
