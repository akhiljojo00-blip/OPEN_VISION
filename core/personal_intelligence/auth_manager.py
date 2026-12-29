"""core/personal_intelligence/auth_manager.py — OAuth 2.0 (desktop, read-only) & token lifecycle.

Google:
  - Installed desktop app OAuth 2.0 flow (loopback redirect, port=0).
  - Minimum strictly read-only scopes:
      * gmail    -> https://www.googleapis.com/auth/gmail.readonly
      * calendar -> https://www.googleapis.com/auth/calendar.readonly
  - Supports token refresh (POST https://oauth2.googleapis.com/token) and
    revocation (POST https://oauth2.googleapis.com/revoke).

Todoist:
  - Official Todoist API v1 Bearer token (https://api.todoist.com/api/v1).
  - Verified via read-only GET /projects before persisting in DPAPI store.

Never logs, prints, or returns raw tokens in status metadata.
Never falls back to JARVIS or ULTRON LLM credentials.
"""
from __future__ import annotations

import datetime
import time
from typing import Any, Callable, Optional

import httpx

from core.personal_intelligence.credential_store import CredentialStore, mask_identity
from core.personal_intelligence.errors import (
    APITimeoutError,
    CredentialExpiredError,
    CredentialMissingError,
    CredentialRevokedError,
    PIError,
)
from core.personal_intelligence.models import ConnectionStatus

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR_READONLY_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"

GOOGLE_SCOPES: dict[str, tuple[str, ...]] = {
    "gmail": (GMAIL_READONLY_SCOPE,),
    "calendar": (CALENDAR_READONLY_SCOPE,),
}

GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URI = "https://oauth2.googleapis.com/revoke"
TODOIST_API_V1_BASE = "https://api.todoist.com/api/v1"


def _audit_auth(action: str, service: str, outcome: str, error: str = "") -> None:
    try:
        from core.ultron import audit, safety
        audit.get_audit_log().record(
            f"pi_auth:{action}",
            mode="personal_intelligence",
            origin="auth_manager",
            safety_level="standard",
            target_summary=service,
            outcome=outcome,
            error=safety.redact(error[:180]) if error else "",
        )
    except Exception:
        pass


class AuthManager:
    """Manages independent read-only authentication for Gmail, Calendar, and Todoist."""

    def __init__(
        self,
        store: Optional[CredentialStore] = None,
        *,
        transport: Optional[httpx.BaseTransport] = None,
        oauth_runner: Optional[Callable[[dict[str, Any], tuple[str, ...]], dict[str, Any]]] = None,
        timeout_s: float = 15.0,
        clock_fn: Callable[[], float] = time.time,
    ) -> None:
        self.store = store or CredentialStore()
        self._transport = transport
        self._oauth_runner = oauth_runner
        self._timeout_s = max(1.0, float(timeout_s))
        self._clock = clock_fn

    def _http_client(self) -> httpx.Client:
        return httpx.Client(timeout=self._timeout_s, transport=self._transport)

    def configure_google_oauth_client(self, client_config: dict[str, Any]) -> None:
        """Store user-provided Google Desktop OAuth client JSON (secret DPAPI-encrypted)."""
        self.store.save_google_client_config(client_config)
        _audit_auth("configure_client", "google", "ok")

    def has_google_oauth_client(self) -> bool:
        return bool(self.store.load_google_client_config())

    def connect_google(self, service: str, *, open_browser: bool = True) -> ConnectionStatus:
        """Run Google installed-app OAuth 2.0 loopback flow for one read-only service."""
        svc = str(service or "").strip().lower()
        if svc not in GOOGLE_SCOPES:
            raise ValueError(f"unsupported Google service: {service!r}")
        client_cfg = self.store.load_google_client_config()
        if not client_cfg:
            raise CredentialMissingError(
                svc,
                "Google Desktop OAuth client is not configured. "
                "See docs/GMAIL_SETUP.md or docs/GOOGLE_CALENDAR_SETUP.md.",
            )
        scopes = GOOGLE_SCOPES[svc]
        try:
            if self._oauth_runner is not None:
                tok = self._oauth_runner(client_cfg, scopes)
            else:
                from google_auth_oauthlib.flow import InstalledAppFlow
                flow = InstalledAppFlow.from_client_config(client_cfg, list(scopes))
                creds = flow.run_local_server(
                    port=0,
                    open_browser=open_browser,
                    access_type="offline",
                    prompt="consent",
                )
                expires_at = creds.expiry.timestamp() if getattr(creds, "expiry", None) else (self._clock() + 3300)
                tok = {
                    "access_token": str(creds.token or ""),
                    "refresh_token": str(creds.refresh_token or ""),
                    "expires_at": float(expires_at),
                    "scopes": list(creds.scopes or scopes),
                    "token_uri": str(getattr(creds, "token_uri", GOOGLE_TOKEN_URI) or GOOGLE_TOKEN_URI),
                }
        except Exception as exc:
            _audit_auth("connect", svc, "failed", str(exc))
            raise PIError(f"Google OAuth flow failed for {svc}: {type(exc).__name__}", service=svc) from exc

        access = str(tok.get("access_token") or "").strip()
        if not access:
            _audit_auth("connect", svc, "failed", "empty access token")
            raise PIError(f"Google OAuth did not return an access token for {svc}.", service=svc)

        account_label = str(tok.get("account_label") or "").strip()
        if not account_label and svc == "gmail":
            account_label = self._probe_gmail_account(access)

        record = {
            "access_token": access,
            "refresh_token": str(tok.get("refresh_token") or ""),
            "expires_at": float(tok.get("expires_at") or (self._clock() + 3300)),
            "scopes": list(tok.get("scopes") or scopes),
            "token_uri": str(tok.get("token_uri") or GOOGLE_TOKEN_URI),
            "account_label": account_label,
            "connected_at_iso": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "last_sync_iso": "",
        }
        self.store.save(svc, record)
        _audit_auth("connect", svc, "ok")
        return self.status(svc)

    def _probe_gmail_account(self, access_token: str) -> str:
        try:
            with self._http_client() as cl:
                r = cl.get(
                    "https://gmail.googleapis.com/gmail/v1/users/me/profile",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if r.status_code == 200:
                    return str((r.json() or {}).get("emailAddress") or "")
        except Exception:
            pass
        return ""

    def connect_todoist(self, api_token: str) -> ConnectionStatus:
        """Validate a Todoist API v1 Bearer token read-only, then store encrypted."""
        tok = str(api_token or "").strip()
        if not tok:
            raise CredentialMissingError("todoist", "Todoist API token cannot be empty.")
        try:
            with self._http_client() as cl:
                r = cl.get(
                    f"{TODOIST_API_V1_BASE}/projects",
                    headers={"Authorization": f"Bearer {tok}"},
                )
        except httpx.TimeoutException as exc:
            _audit_auth("connect", "todoist", "timeout", str(exc))
            raise APITimeoutError("todoist", "Timed out validating Todoist token.") from exc
        except Exception as exc:
            _audit_auth("connect", "todoist", "failed", str(exc))
            raise PIError(f"Could not reach Todoist API v1: {type(exc).__name__}", service="todoist") from exc

        if r.status_code in (401, 403):
            _audit_auth("connect", "todoist", "unauthorized")
            raise CredentialRevokedError("todoist", "Todoist rejected the provided API token.")
        if r.status_code >= 400:
            _audit_auth("connect", "todoist", "failed", f"http {r.status_code}")
            raise PIError(f"Todoist validation failed (HTTP {r.status_code}).", service="todoist")

        self.store.save("todoist", {
            "api_token": tok,
            "scopes": ["data:read"],
            "account_label": "Todoist account",
            "connected_at_iso": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "last_sync_iso": "",
        })
        _audit_auth("connect", "todoist", "ok")
        return self.status("todoist")

    def get_access_token(self, service: str, *, auto_refresh: bool = True) -> str:
        """Return a valid token for `service`, refreshing Google tokens when expired."""
        svc = str(service or "").strip().lower()
        rec = self.store.load(svc)
        if not rec:
            raise CredentialMissingError(svc)

        if svc == "todoist":
            tok = str(rec.get("api_token") or "").strip()
            if not tok:
                raise CredentialMissingError(svc)
            return tok

        access = str(rec.get("access_token") or "").strip()
        expires_at = float(rec.get("expires_at") or 0.0)
        needs_refresh = (not access) or (expires_at > 0 and self._clock() >= (expires_at - 60.0))
        if not needs_refresh:
            return access
        if not auto_refresh:
            raise CredentialExpiredError(svc)
        return self.refresh_google_token(svc)

    def refresh_google_token(self, service: str) -> str:
        """Refresh a Google OAuth access token using stored refresh_token & client config."""
        svc = str(service or "").strip().lower()
        rec = self.store.load(svc)
        refresh_tok = str(rec.get("refresh_token") or "").strip()
        if not refresh_tok:
            raise CredentialExpiredError(svc, f"{svc} access token expired and no refresh token is stored.")
        client_cfg = self.store.load_google_client_config()
        installed = client_cfg.get("installed") if isinstance(client_cfg.get("installed"), dict) else {}
        client_id = str(installed.get("client_id") or "").strip()
        client_secret = str(installed.get("client_secret") or "").strip()
        if not client_id:
            raise CredentialMissingError(svc, "Google Desktop OAuth client config is missing.")

        token_uri = str(rec.get("token_uri") or installed.get("token_uri") or GOOGLE_TOKEN_URI)
        form = {
            "client_id": client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh_tok,
        }
        if client_secret:
            form["client_secret"] = client_secret
        try:
            with self._http_client() as cl:
                r = cl.post(token_uri, data=form)
        except httpx.TimeoutException as exc:
            _audit_auth("refresh", svc, "timeout", str(exc))
            raise APITimeoutError(svc, f"Timed out refreshing {svc} token.") from exc
        except Exception as exc:
            _audit_auth("refresh", svc, "failed", str(exc))
            raise PIError(f"Failed refreshing {svc} token: {type(exc).__name__}", service=svc) from exc

        if r.status_code in (400, 401, 403):
            err_body = ""
            try:
                err_body = str((r.json() or {}).get("error") or "")
            except Exception:
                pass
            _audit_auth("refresh", svc, "revoked", err_body or f"http {r.status_code}")
            if "invalid_grant" in err_body.lower() or r.status_code in (401, 403):
                raise CredentialRevokedError(svc)
            raise CredentialExpiredError(svc)

        if r.status_code >= 400:
            raise PIError(f"Token refresh failed for {svc} (HTTP {r.status_code}).", service=svc)

        body = r.json() if r.content else {}
        new_access = str(body.get("access_token") or "").strip()
        if not new_access:
            raise CredentialExpiredError(svc, f"{svc} refresh response omitted access_token.")
        expires_in = float(body.get("expires_in") or 3600.0)
        self.store.update_fields(svc, {
            "access_token": new_access,
            "expires_at": self._clock() + expires_in,
        })
        _audit_auth("refresh", svc, "ok")
        return new_access

    def disconnect(self, service: str, *, revoke: bool = True) -> bool:
        """Revoke Google token (best-effort) and wipe local DPAPI credentials for `service`."""
        svc = str(service or "").strip().lower()
        rec = self.store.load(svc)
        if revoke and rec and svc in GOOGLE_SCOPES:
            tok = str(rec.get("refresh_token") or rec.get("access_token") or "").strip()
            if tok:
                try:
                    with self._http_client() as cl:
                        cl.post(GOOGLE_REVOKE_URI, data={"token": tok})
                except Exception:
                    pass
        removed = self.store.delete(svc)
        _audit_auth("disconnect", svc, "ok" if removed else "already_disconnected")
        return removed

    def mark_synced(self, service: str) -> None:
        svc = str(service or "").strip().lower()
        if self.store.exists(svc):
            ts_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self.store.update_fields(svc, {"last_sync_iso": ts_iso})

    def status(self, service: str) -> ConnectionStatus:
        svc = str(service or "").strip().lower()
        rec = self.store.load(svc)
        if not rec:
            return ConnectionStatus(
                service=svc,
                connected=False,
                state="disconnected",
                read_only=True,
            )
        scopes = tuple(str(s) for s in (rec.get("scopes") or ()))
        label = mask_identity(str(rec.get("account_label") or ""))
        last_sync = str(rec.get("last_sync_iso") or "")
        if svc in GOOGLE_SCOPES:
            exp = float(rec.get("expires_at") or 0.0)
            has_ref = bool(rec.get("refresh_token"))
            if exp > 0 and self._clock() >= exp and not has_ref:
                return ConnectionStatus(
                    service=svc,
                    connected=False,
                    state="expired",
                    account_label=label,
                    last_sync_iso=last_sync,
                    scopes=scopes,
                    error="Access token expired without refresh token.",
                    read_only=True,
                )
        return ConnectionStatus(
            service=svc,
            connected=True,
            state="connected",
            account_label=label,
            last_sync_iso=last_sync,
            scopes=scopes,
            read_only=True,
        )
