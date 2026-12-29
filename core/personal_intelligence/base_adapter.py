"""core/personal_intelligence/base_adapter.py — Read-only adapter base with timeout, backoff & audit."""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

import httpx

from core.personal_intelligence.auth_manager import AuthManager
from core.personal_intelligence.errors import (
    APITimeoutError,
    CredentialRevokedError,
    MalformedResponseError,
    PIError,
    RateLimitError,
    ReadOnlyViolationError,
)
from core.personal_intelligence.models import ConnectionStatus
from core.ultron import audit, safety


class BaseReadOnlyAdapter:
    """Shared HTTP GET helper with timeouts, bounded retry/backoff, 429 handling, and redacted audit."""

    service_name: str = ""

    def __init__(
        self,
        auth: AuthManager,
        *,
        transport: Optional[httpx.BaseTransport] = None,
        timeout_s: float = 12.0,
        max_retries: int = 2,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.auth = auth
        self._transport = transport
        self._timeout_s = max(1.0, float(timeout_s))
        self._max_retries = max(0, min(4, int(max_retries)))
        self._sleep = sleep_fn

    def status(self) -> ConnectionStatus:
        return self.auth.status(self.service_name)

    def _refuse_write(self, operation: str) -> None:
        self._audit(operation, "blocked", "read-only policy enforced")
        raise ReadOnlyViolationError(self.service_name, operation)

    def _audit(self, op: str, outcome: str, error: str = "", latency_ms: float = 0.0) -> None:
        try:
            audit.get_audit_log().record(
                f"pi_{self.service_name}:{op}",
                mode="personal_intelligence",
                origin=f"{self.service_name}_adapter",
                safety_level="allow",
                target_summary=self.service_name,
                outcome=outcome,
                latency_ms=latency_ms,
                error=safety.redact(error[:180]) if error else "",
            )
        except Exception:
            pass

    def _get_json(
        self,
        url: str,
        *,
        params: Optional[dict[str, Any]] = None,
        op: str = "fetch",
        refresh_on_401: bool = True,
    ) -> Any:
        """Execute a strictly read-only HTTP GET with bounded backoff & safe errors."""
        t0 = time.perf_counter()
        token = self.auth.get_access_token(self.service_name)
        refreshed_once = False
        last_err: Optional[Exception] = None

        for attempt in range(self._max_retries + 1):
            try:
                with httpx.Client(timeout=self._timeout_s, transport=self._transport) as cl:
                    resp = cl.get(
                        url,
                        params=params,
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Accept": "application/json",
                        },
                    )
            except httpx.TimeoutException as exc:
                last_err = APITimeoutError(self.service_name)
                if attempt < self._max_retries:
                    self._sleep(min(2.0, 0.3 * (2 ** attempt)))
                    continue
                self._audit(op, "timeout", str(exc), (time.perf_counter() - t0) * 1000.0)
                raise last_err from exc
            except httpx.HTTPError as exc:
                last_err = PIError(
                    f"{self.service_name} network error: {type(exc).__name__}",
                    service=self.service_name,
                )
                if attempt < self._max_retries:
                    self._sleep(min(2.0, 0.3 * (2 ** attempt)))
                    continue
                self._audit(op, "network_error", type(exc).__name__, (time.perf_counter() - t0) * 1000.0)
                raise last_err from exc

            if resp.status_code == 401:
                if refresh_on_401 and not refreshed_once and self.service_name in ("gmail", "calendar"):
                    refreshed_once = True
                    token = self.auth.refresh_google_token(self.service_name)
                    continue
                self._audit(op, "revoked", "http 401", (time.perf_counter() - t0) * 1000.0)
                raise CredentialRevokedError(self.service_name)

            if resp.status_code == 403:
                self._audit(op, "forbidden", "http 403", (time.perf_counter() - t0) * 1000.0)
                raise CredentialRevokedError(
                    self.service_name,
                    f"{self.service_name} denied access (HTTP 403). Check OAuth scopes or reconnect.",
                )

            if resp.status_code == 429:
                try:
                    retry_after = float(resp.headers.get("Retry-After") or "1")
                except ValueError:
                    retry_after = 1.0
                if attempt < self._max_retries:
                    self._sleep(min(3.0, max(0.05, retry_after)))
                    continue
                self._audit(op, "rate_limited", f"http 429 retry_after={retry_after}", (time.perf_counter() - t0) * 1000.0)
                raise RateLimitError(self.service_name, retry_after_s=retry_after)

            if 500 <= resp.status_code < 600 and attempt < self._max_retries:
                self._sleep(min(2.0, 0.3 * (2 ** attempt)))
                continue

            if resp.status_code >= 400:
                self._audit(op, "http_error", f"http {resp.status_code}", (time.perf_counter() - t0) * 1000.0)
                raise PIError(
                    f"{self.service_name} returned HTTP {resp.status_code}.",
                    service=self.service_name,
                )

            try:
                data = resp.json()
            except Exception as exc:
                self._audit(op, "malformed", "invalid json", (time.perf_counter() - t0) * 1000.0)
                raise MalformedResponseError(self.service_name, "Response was not valid JSON.") from exc

            self.auth.mark_synced(self.service_name)
            self._audit(op, "ok", latency_ms=(time.perf_counter() - t0) * 1000.0)
            return data

        if last_err is not None:
            raise last_err
        raise PIError(f"{self.service_name} request failed.", service=self.service_name)
