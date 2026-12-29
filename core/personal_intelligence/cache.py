"""core/personal_intelligence/cache.py — Bounded TTL metadata cache (no full email bodies on disk)."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Optional

DEFAULT_TTL_S = 300
DEFAULT_MAX_ITEMS = 100


class BoundedCache:
    """Thread-safe per-service bounded TTL cache with optional metadata-only persistence."""

    def __init__(
        self,
        *,
        ttl_s: int = DEFAULT_TTL_S,
        max_items: int = DEFAULT_MAX_ITEMS,
        persist_path: Optional[Path | str] = None,
        clock_fn=time.monotonic,
    ) -> None:
        self.ttl_s = max(1, int(ttl_s))
        self.max_items = max(1, int(max_items))
        self._persist_path = Path(persist_path) if persist_path is not None else None
        self._clock = clock_fn
        self._lock = threading.RLock()
        # {service: {key: (expires_monotonic, value)}}
        self._entries: dict[str, dict[str, tuple[float, Any]]] = {}

    def configure(self, *, ttl_s: Optional[int] = None, max_items: Optional[int] = None) -> None:
        with self._lock:
            if ttl_s is not None:
                self.ttl_s = max(1, int(ttl_s))
            if max_items is not None:
                self.max_items = max(1, int(max_items))

    def get(self, service: str, key: str) -> Optional[Any]:
        now = self._clock()
        with self._lock:
            bucket = self._entries.get(service)
            if not bucket:
                return None
            item = bucket.get(key)
            if item is None:
                return None
            expires_at, val = item
            if now >= expires_at:
                bucket.pop(key, None)
                return None
            return val

    def set(self, service: str, key: str, value: Any, *, ttl_s: Optional[int] = None) -> None:
        now = self._clock()
        ttl = max(1, int(self.ttl_s if ttl_s is None else ttl_s))
        with self._lock:
            bucket = self._entries.setdefault(service, {})
            # Drop expired entries first, then enforce max_items by earliest expiry.
            expired = [k for k, (exp, _v) in bucket.items() if now >= exp]
            for k in expired:
                bucket.pop(k, None)
            if len(bucket) >= self.max_items and key not in bucket:
                oldest = min(bucket.items(), key=lambda kv: kv[1][0])[0]
                bucket.pop(oldest, None)
            bucket[key] = (now + ttl, value)

    def clear(self, service: Optional[str] = None) -> int:
        """Clear cache for one service (or all services). Returns cleared item count."""
        with self._lock:
            if service is None:
                count = sum(len(b) for b in self._entries.values())
                self._entries.clear()
                if self._persist_path and self._persist_path.exists():
                    try:
                        self._persist_path.unlink()
                    except Exception:
                        pass
                return count
            bucket = self._entries.pop(service, {})
            return len(bucket)

    def stats(self) -> dict[str, int]:
        now = self._clock()
        with self._lock:
            out: dict[str, int] = {}
            for svc, bucket in self._entries.items():
                out[svc] = sum(1 for exp, _v in bucket.values() if now < exp)
            return out

    def persist_metadata_snapshot(self, service: str, items: list[dict[str, Any]]) -> None:
        """Optionally persist sanitized metadata ONLY (explicitly strips body_text)."""
        if self._persist_path is None:
            return
        safe_items: list[dict[str, Any]] = []
        for raw in items[: self.max_items]:
            d = asdict(raw) if is_dataclass(raw) else dict(raw)
            d.pop("body_text", None)   # Never store full email bodies on disk!
            d.pop("access_token", None)
            d.pop("refresh_token", None)
            safe_items.append(d)
        with self._lock:
            data: dict[str, Any] = {}
            if self._persist_path.exists():
                try:
                    data = json.loads(self._persist_path.read_text(encoding="utf-8"))
                except Exception:
                    data = {}
            data[service] = {
                "saved_at": time.time(),
                "ttl_s": self.ttl_s,
                "items": safe_items,
            }
            self._persist_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._persist_path.with_name(f"{self._persist_path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
            try:
                os.replace(tmp, self._persist_path)
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except Exception:
                        pass
