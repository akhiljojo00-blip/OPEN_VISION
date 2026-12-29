"""
core/ultron/pilot.py — Thin silent, low-latency Pilot Mode coordinator.

Reuses existing Mark LVII / VISION infrastructure with zero parallel engine:
  - Tier 1: core.ultron.fastpath (deterministic zero-LLM local intents)
  - Tier 2 & 3: actions.vision_task -> core.ultron.loop.ExecutionEngine
                (UIA / DOM control targeting + validated Set-of-Marks vision
                fallback), with say_fn=None and no TTS / request_say calls.
  - Safety: preserves core.confirm, core.ultron.audit, core.input_arbitrator,
            core.ultron.stop, ultron_enabled=False, and manual_hardware_verified=False.

Zero Qt imports. Safe to call from any worker thread.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from core import confirm, outcome
from core.ultron import fastpath, safety

_last_partial_lock = threading.Lock()
_last_partial_text: str = ""
_last_partial_match: Optional[fastpath.FastAction] = None


@dataclass(frozen=True)
class PilotPrep:
    """Read-only speculative preparation performed during streaming partial speech."""
    text: str
    kicked: bool
    matched_fastpath: Optional[fastpath.FastAction] = None
    diverged: bool = False


def is_pilot_mode() -> bool:
    """True only when config pilot_mode is explicitly enabled (default False)."""
    try:
        from memory.config_manager import get_pilot_mode
        return bool(get_pilot_mode())
    except Exception:
        return False


def set_pilot_mode(enabled: bool) -> None:
    """Persist pilot_mode flag safely via config_manager."""
    from memory.config_manager import set_pilot_mode as _save_pilot_mode
    _save_pilot_mode(bool(enabled))


def reset_partial_state() -> None:
    """Clear cached partial transcript prefix (called on turn completion or stop)."""
    global _last_partial_text, _last_partial_match
    with _last_partial_lock:
        _last_partial_text = ""
        _last_partial_match = None


def rearm_stop_if_idle(*, stop_ctrl: Any = None) -> bool:
    """Clear a stale latched StopController state before a brand-new user turn.

    Never clears stop state while an ULTRON task worker is still actively running
    or unwinding (mid-flight emergency stop remains strictly enforced).
    """
    try:
        from actions import vision_task as vt
        if vt._active_running():
            return False
    except Exception:
        pass
    try:
        if stop_ctrl is None:
            from core.ultron import stop as stop_mod
            stop_ctrl = stop_mod.get_stop_controller()
        if stop_ctrl is None or not stop_ctrl.is_stopped():
            return False
        stop_ctrl.reset()
        return True
    except Exception:
        return False


def _emit_silent_status(player: Any, mode: str, state: str, detail: str) -> None:
    """Thread-safe silent HUD status + optional log update (NEVER calls request_say/TTS)."""
    msg = str(detail or "")[:120]
    if player is None:
        return
    fn = getattr(player, "set_ultron_status", None)
    if callable(fn):
        try:
            fn(mode, state, msg)
        except Exception:
            pass
    log_fn = getattr(player, "write_log", None)
    if callable(log_fn) and msg:
        try:
            log_fn(f"PILOT [{state}]: {msg}")
        except Exception:
            pass


def _is_diverged(prev: str, cur: str) -> bool:
    """True when a new partial transcript abandons the previous prefix."""
    if not prev or not cur:
        return False
    p = " ".join(prev.lower().split())
    c = " ".join(cur.lower().split())
    if not p or not c:
        return False
    if c.startswith(p) or p.startswith(c):
        return False
    return True


def prepare_from_partial(
    text: str,
    *,
    snapshotter: Any = None,
    kick_fn: Optional[Callable[[str], bool]] = None,
    cancel_fn: Optional[Callable[[str], bool]] = None,
) -> PilotPrep:
    """Speculative, strictly read-only prep triggered by streaming partial speech.

    1. Kicks Snapshotter.kick("partial") so UIA + screen capture overlap speech.
    2. Runs fastpath.match(text) without executing anything.
    3. Cancels any stale in-flight router request if the partial transcript diverges.
    """
    global _last_partial_text, _last_partial_match

    cleaned = " ".join(str(text or "").strip().split())
    if not cleaned:
        return PilotPrep(text="", kicked=False, matched_fastpath=None, diverged=False)

    with _last_partial_lock:
        prev = _last_partial_text
        diverged = _is_diverged(prev, cleaned)
        _last_partial_text = cleaned

    if diverged:
        if callable(cancel_fn):
            try:
                cancel_fn("partial_diverged")
            except Exception:
                pass
        else:
            try:
                from actions import vision_task as vt
                vt.cancel_active_router("partial_diverged")
            except Exception:
                pass

    kicked = False
    try:
        if snapshotter is not None and hasattr(snapshotter, "kick"):
            kicked = bool(snapshotter.kick("partial"))
        elif callable(kick_fn):
            kicked = bool(kick_fn("partial"))
        else:
            from actions import vision_task as vt
            kicked = bool(vt.kick_snapshot("partial"))
    except Exception:
        kicked = False

    matched = fastpath.match(cleaned)
    with _last_partial_lock:
        _last_partial_match = matched

    return PilotPrep(
        text=cleaned,
        kicked=kicked,
        matched_fastpath=matched,
        diverged=diverged,
    )


def dispatch(
    text: str,
    *,
    player: Any = None,
    redirect: bool = True,
    audit_log: Any = None,
    stop_ctrl: Any = None,
    fastpath_fn: Optional[Callable[..., Optional[fastpath.FastResult]]] = None,
    run_task_fn: Optional[Callable[..., str]] = None,
) -> dict[str, Any]:
    """Dispatch a finalized Pilot Mode command silently (Tier 1 -> Tier 2/3).

    Returns a compact dict describing tier/status/detail without invoking TTS.
    """
    reset_partial_state()
    cleaned = " ".join(str(text or "").strip().split())
    if not cleaned:
        return {"handled": False, "tier": "none", "status": "ignored", "detail": "empty command"}

    t0 = time.perf_counter()

    # Deterministic emergency stop takes priority over all tiers.
    low = cleaned.lower().strip(".,!?")
    if low in (
        "stop", "stop now", "halt", "cancel task", "emergency stop",
        "vision stop", "ultron stop", "jarvis stop", "pilot stop",
    ):
        try:
            from actions import vision_task as vt
            stopped = bool(vt.cancel_active_task("pilot_stop", player=player))
        except Exception as exc:
            return {"handled": True, "tier": "stop", "status": "failed", "detail": str(exc)}
        _emit_silent_status(player, "PILOT", "CANCELLED", "stopped immediately" if stopped else "nothing running")
        return {"handled": True, "tier": "stop", "status": "cancelled", "detail": "stopped"}

    # Brand-new user turn: clear any stale latched stop from a previous aborted
    # command and re-baseline the cursor position (only when no worker is active).
    rearm_stop_if_idle(stop_ctrl=stop_ctrl)

    # Tier 1: deterministic zero-LLM local intents.
    action = fastpath.match(cleaned)
    if action is not None:
        if action.requires_confirm and fastpath_fn is None:
            msg = confirm.request(
                f"fastpath_{action.kind}",
                f"Confirm {action.kind}",
                f"Pilot goal: {safety.redact(cleaned)}",
                lambda: fastpath.execute(
                    fastpath.FastAction(action.kind, action.args, requires_confirm=False),
                    player=player,
                    audit_log=audit_log,
                ).detail,
                tier=confirm.TIER_STANDARD,
            )
            _emit_silent_status(player, "PILOT", "CONFIRM", msg)
            return {
                "handled": True,
                "tier": "fastpath",
                "status": "confirm_pending",
                "detail": msg,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            }

        if fastpath_fn is not None:
            fr = fastpath_fn(cleaned, player=player, audit_log=audit_log)
        else:
            fr = fastpath.execute(action, player=player, audit_log=audit_log)

        if fr is not None and fr.handled:
            st = "confirm_pending" if fr.requires_confirm else ("success" if fr.ok else "failed")
            _emit_silent_status(player, "PILOT", st.upper(), f"{fr.kind}: {fr.detail} ({fr.latency_ms:.0f} ms)")
            return {
                "handled": True,
                "tier": "fastpath",
                "status": st,
                "kind": fr.kind,
                "detail": fr.detail,
                "latency_ms": fr.latency_ms,
            }

    # Tier 2 & 3: delegate to existing ULTRON ExecutionEngine silently (no TTS).
    if run_task_fn is not None:
        res_str = run_task_fn(cleaned, redirect=redirect, player=player, silent=True)
    else:
        from actions import vision_task as vt
        res_str = vt.run_desktop_task(cleaned, redirect=redirect, player=player, silent=True)

    failed = str(res_str).startswith("status=failed")
    st = "failed" if failed else "started"
    _emit_silent_status(player, "PILOT" if not failed else "JARVIS", st.upper(), str(res_str)[:120])
    return {
        "handled": True,
        "tier": "engine",
        "status": st,
        "detail": str(res_str),
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
    }


def format_result(res: dict[str, Any]) -> str:
    """Short status summary suitable for logs or test assertions."""
    if not res.get("handled"):
        return outcome.failed("pilot", str(res.get("detail") or "not handled"))
    return f"pilot[{res.get('tier')}] status={res.get('status')} {res.get('detail', '')}".strip()
