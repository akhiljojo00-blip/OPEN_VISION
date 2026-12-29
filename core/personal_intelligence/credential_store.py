"""core/personal_intelligence/credential_store.py — Isolated DPAPI credential store.

Reuses VISION's existing Windows DPAPI fail-closed encryption helpers from
memory.config_manager (_dpapi_protect / _dpapi_unprotect) against a dedicated
file `config/personal_intelligence_credentials.json`, so production
`config/api_keys.json` is NEVER modified or mixed with OAuth/service tokens.

Guarantees:
  - Fail-closed encryption on Windows (no plaintext fallback on DPAPI error).
  - Atomic temporary-file replace writes protected by RLock.
  - Zero tokens returned in public status summaries or logs.
  - Injectable path via use_temp_store() for isolated tests.
"""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

from memory import config_manager as cm

BASE_DIR = cm.get_base_dir()
DEFAULT_STORE_PATH = BASE_DIR / "config" / "personal_intelligence_credentials.json"

_VALID_SERVICES = frozenset({"gmail", "calendar", "todoist"})
_SECRET_FIELDS = frozenset({
    "access_token",
    "refresh_token",
    "api_token",
    "client_secret",
    "token",
})


def mask_identity(raw: str) -> str:
    """Safely mask an email address or account label for UI/status display."""
    s = str(raw or "").strip()
    if not s:
        return ""
    if "@" in s:
        local, _, domain = s.partition("@")
        if len(local) <= 2:
            return f"{local[:1]}***@{domain}"
        return f"{local[:2]}***@{domain}"
    if len(s) <= 4:
        return "***"
    return f"{s[:2]}***{s[-2:]}"


class CredentialStore:
    """Thread-safe DPAPI-backed store isolated from config/api_keys.json."""

    def __init__(self, store_path: Optional[Path | str] = None) -> None:
        self._path = Path(store_path) if store_path is not None else DEFAULT_STORE_PATH
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        return self._path

    def _read_raw(self) -> dict[str, Any]:
        with self._lock:
            if not self._path.exists():
                return {}
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

    def _write_raw(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(
                f"{self._path.name}.{os.getpid()}.{threading.get_ident()}.{time.perf_counter_ns()}.tmp"
            )
            tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
            try:
                os.replace(tmp, self._path)
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except Exception:
                        pass

    @staticmethod
    def _encrypt_record(record: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in record.items():
            if k in _SECRET_FIELDS and isinstance(v, str) and v:
                out[k] = cm._dpapi_protect(v)
            else:
                out[k] = v
        return out

    @staticmethod
    def _decrypt_record(record: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in record.items():
            if k in _SECRET_FIELDS and isinstance(v, str) and v.startswith("DPAPI:"):
                out[k] = cm._dpapi_unprotect(v, preserve_on_failure=False)
            else:
                out[k] = v
        return out

    @staticmethod
    def _check_service(service: str) -> str:
        s = str(service or "").strip().lower()
        if s not in _VALID_SERVICES:
            raise ValueError(f"unsupported Personal Intelligence service: {service!r}")
        return s

    def save(self, service: str, payload: dict[str, Any]) -> None:
        """Persist encrypted credentials for one service without touching others."""
        svc = self._check_service(service)
        with self._lock:
            data = self._read_raw()
            services = dict(data.get("services") or {})
            record = dict(payload or {})
            # Never store plaintext client_secrets or tokens; DPAPI-protect every secret field.
            services[svc] = self._encrypt_record(record)
            data["services"] = services
            data["version"] = 1
            self._write_raw(data)

    def load(self, service: str) -> dict[str, Any]:
        """Load decrypted credentials for one service (returns {} when unset)."""
        svc = self._check_service(service)
        with self._lock:
            data = self._read_raw()
            services = data.get("services") or {}
            rec = services.get(svc)
            if not isinstance(rec, dict):
                return {}
            return self._decrypt_record(rec)

    def exists(self, service: str) -> bool:
        svc = self._check_service(service)
        data = self._read_raw()
        rec = (data.get("services") or {}).get(svc)
        return isinstance(rec, dict) and bool(rec)

    def is_encrypted_on_disk(self, service: str, field_name: str = "access_token") -> bool:
        """Verify secret field on disk carries DPAPI prefix (never exposes value)."""
        svc = self._check_service(service)
        data = self._read_raw()
        rec = (data.get("services") or {}).get(svc)
        if not isinstance(rec, dict):
            return False
        val = rec.get(field_name)
        return isinstance(val, str) and val.startswith("DPAPI:")

    def update_fields(self, service: str, fields: dict[str, Any]) -> None:
        svc = self._check_service(service)
        with self._lock:
            cur = self.load(svc)
            cur.update(fields or {})
            self.save(svc, cur)

    def delete(self, service: str) -> bool:
        """Remove stored credentials for a single service."""
        svc = self._check_service(service)
        with self._lock:
            data = self._read_raw()
            services = dict(data.get("services") or {})
            existed = svc in services
            services.pop(svc, None)
            data["services"] = services
            if services:
                self._write_raw(data)
            elif self._path.exists():
                self._write_raw(data)
            return existed

    def save_google_client_config(self, client_config: dict[str, Any]) -> None:
        """Store Desktop OAuth client_id & DPAPI-protected client_secret."""
        installed = client_config.get("installed") if isinstance(client_config.get("installed"), dict) else client_config
        cid = str(installed.get("client_id") or "").strip()
        csec = str(installed.get("client_secret") or "").strip()
        if not cid:
            raise ValueError("Google OAuth client config is missing client_id")
        with self._lock:
            data = self._read_raw()
            enc_sec = cm._dpapi_protect(csec) if csec else ""
            data["google_oauth_client"] = {
                "client_id": cid,
                "client_secret": enc_sec,
                "auth_uri": str(installed.get("auth_uri") or "https://accounts.google.com/o/oauth2/auth"),
                "token_uri": str(installed.get("token_uri") or "https://oauth2.googleapis.com/token"),
                "redirect_uris": list(installed.get("redirect_uris") or ["http://localhost"]),
            }
            data["version"] = 1
            self._write_raw(data)

    def load_google_client_config(self) -> dict[str, Any]:
        with self._lock:
            data = self._read_raw()
            raw = data.get("google_oauth_client")
            if not isinstance(raw, dict) or not raw.get("client_id"):
                return {}
            sec = str(raw.get("client_secret") or "")
            if sec.startswith("DPAPI:"):
                sec = cm._dpapi_unprotect(sec, preserve_on_failure=False)
            return {
                "installed": {
                    "client_id": str(raw.get("client_id")),
                    "client_secret": sec,
                    "auth_uri": str(raw.get("auth_uri") or "https://accounts.google.com/o/oauth2/auth"),
                    "token_uri": str(raw.get("token_uri") or "https://oauth2.googleapis.com/token"),
                    "redirect_uris": list(raw.get("redirect_uris") or ["http://localhost"]),
                }
            }

    def save_privacy_settings(self, settings: dict[str, Any]) -> None:
        with self._lock:
            data = self._read_raw()
            data["privacy"] = dict(settings or {})
            data["version"] = 1
            self._write_raw(data)

    def load_privacy_settings(self) -> dict[str, Any]:
        data = self._read_raw()
        p = data.get("privacy")
        return dict(p) if isinstance(p, dict) else {}

    def safe_metadata(self, service: str) -> dict[str, Any]:
        """Return ONLY non-secret status metadata safe for UI/logs."""
        svc = self._check_service(service)
        rec = self.load(svc)
        if not rec:
            return {"connected": False, "account_label": "", "scopes": [], "last_sync_iso": ""}
        return {
            "connected": True,
            "account_label": mask_identity(str(rec.get("account_label") or "")),
            "scopes": list(rec.get("scopes") or []),
            "last_sync_iso": str(rec.get("last_sync_iso") or ""),
            "expires_at": float(rec.get("expires_at") or 0.0),
            "has_refresh_token": bool(rec.get("refresh_token")),
        }

    def clear_all(self) -> None:
        with self._lock:
            if self._path.exists():
                self._path.unlink()


@contextmanager
def use_temp_store(path: Path | str):
    """Context manager yielding an isolated temporary CredentialStore."""
    yield CredentialStore(Path(path))
