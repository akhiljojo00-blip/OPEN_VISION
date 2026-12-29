"""
core/ultron/fastpath.py — Deterministic zero-LLM handlers for simple desktop actions.

Matches ONLY strictly anchored, unambiguous user commands (never triggers on
keywords embedded inside conversational sentences or compound multi-step
requests). Reuses existing Mark LVII infrastructure:
  - actions.open_app.open_app   (shell-free launch + process verification)
  - core.appidentity            (alias normalization & process lookup)
  - core.screenact              (halt checks, self-window guard, key normalization)
  - core.input_arbitrator       (pointer/keyboard lease safety)
  - actions.computer_settings   (media & volume controls)
"""
from __future__ import annotations

import re
import shutil
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from core import appidentity, input_arbitrator, screenact

# Optional polite lead-in and trailing filler stripped before FULLMATCH.
_LEAD_RE = re.compile(r"^(?:please|hey\s+(?:jarvis|vision|ultron)|jarvis|vision|ultron)[,\s]+", re.I)
_TAIL_RE = re.compile(r"(?:\s+(?:please|now|for\s+me))?\s*[.!?]*$", re.I)

# Strict app-name validator: no shell metacharacters, slashes, or URI schemes.
_BAD_APP_CHARS = re.compile(r"[;&|`$><\\/:*?\"'\r\n]")
_MULTI_CLAUSE_RE = re.compile(r"\b(?:and\s+then|and|then|to|for|with|search|go\s+to|find|write|type|send|click)\b", re.I)

# Commands that MUST confirm before closing/losing work (never auto-fired).
_CONFIRM_ACTIONS = frozenset({"close_tab", "close_named_tab", "close_window"})

# Words that indicate a tab/shortcut/UI control rather than an application name (prevents row #563).
_NON_APP_WORDS_RE = re.compile(r"\b(?:tab|tabs|shortcut|icon|screen|in\s+this|in\s+the|page|link|button|bar)\b", re.I)

# Non-close window verbs: phrases containing any of these must NEVER match close/close_tab.
_NON_CLOSE_GUARD_RE = re.compile(
    r"\b(?:minimize|minimise|hide|shrink|send\s+to\s+taskbar|maximize|maximise|restore|unminimize|unminimise)\b",
    re.I,
)

# Nouns where "hide <X>" is NOT a window-minimize request.
_NON_WINDOW_HIDE_RE = re.compile(
    r"\b(?:password|secret|file|folder|message|notification|notifications|sidebar|menu|panel|column|text|tab|tabs|toolbar|bar|icon|icons|desktop|cursor|mouse)\b",
    re.I,
)

_WINDOW_TARGET_RE = r"(?P<target>[A-Za-z0-9][A-Za-z0-9 .+\-_]{0,40})"

# Exact command patterns (applied with fullmatch after lead/tail strip).
# Fixed, unambiguous intents are ordered BEFORE generic `open_app` so they never collide.
_PATTERNS: list[tuple[str, re.Pattern[str], Callable[[re.Match[str]], dict[str, Any]]]] = [
    # Deterministic Win32 window-state controls (zero LLM, zero caption-button clicking).
    ("minimize_window", re.compile(rf"^(?:minimize|minimise|shrink)(?:\s+{_WINDOW_TARGET_RE})?$", re.I),
     lambda m: {"target": (m.group("target") or "").strip()}),
    ("minimize_window", re.compile(rf"^send\s+(?:(?P<target>[A-Za-z0-9][A-Za-z0-9 .+\-_]{{0,40}})\s+)?to\s+(?:the\s+)?taskbar$", re.I),
     lambda m: {"target": (m.group("target") or "").strip()}),
    ("minimize_window", re.compile(rf"^hide(?:\s+{_WINDOW_TARGET_RE})?$", re.I),
     lambda m: {"target": (m.group("target") or "").strip()}),
    ("maximize_window", re.compile(rf"^(?:maximize|maximise)(?:\s+{_WINDOW_TARGET_RE})?$", re.I),
     lambda m: {"target": (m.group("target") or "").strip()}),
    ("restore_window", re.compile(rf"^(?:restore|unminimize|unminimise|unhide)(?:\s+{_WINDOW_TARGET_RE})?$", re.I),
     lambda m: {"target": (m.group("target") or "").strip()}),
    ("focus_window", re.compile(rf"^(?:switch\s+to|focus(?:\s+on)?|bring\s+up)\s+{_WINDOW_TARGET_RE}$", re.I),
     lambda m: {"target": (m.group("target") or "").strip()}),

    # Fixed tab / site-shortcut / nav commands placed BEFORE open_app so they never collide.
    ("open_site", re.compile(r"^(?:open|launch|go\s+to)\s+(?:the\s+)?(?P<site>[A-Za-z][A-Za-z0-9]{0,24})(?:\s+(?:shortcut|site|website|page|tab))?$", re.I),
     lambda m: {"site": m.group("site").strip().lower()}),
    ("next_tab", re.compile(r"^(?:switch\s+to\s+(?:the\s+)?)?next\s+tab$", re.I), lambda _m: {}),
    ("prev_tab", re.compile(r"^(?:switch\s+to\s+(?:the\s+)?)?(?:previous|prev)\s+tab$", re.I), lambda _m: {}),
    ("new_tab", re.compile(r"^(?:open\s+(?:a\s+)?)?new\s+tab$", re.I), lambda _m: {}),
    ("close_named_tab", re.compile(r"^close\s+(?:the\s+|that\s+|one\s+)?(?P<site>[A-Za-z0-9][A-Za-z0-9 .+\-_]{0,30})\s+tab(?:\s+in\s+(?:the\s+|this\s+)?(?P<browser>chrome|edge|firefox|brave|opera))?(?:\s+window|\s+screen)?$", re.I),
     lambda m: {"site": m.group("site").strip(), "browser": (m.group("browser") or "chrome").strip().lower()}),
    ("close_tab", re.compile(r"^close\s+(?:the\s+|this\s+|one\s+)?tab$", re.I), lambda _m: {}),
    ("switch_window", re.compile(r"^(?:switch\s+window|next\s+window|alt\s*\+\s*tab)$", re.I), lambda _m: {}),
    ("go_back", re.compile(r"^go\s+back$", re.I), lambda _m: {}),
    ("go_forward", re.compile(r"^go\s+forward$", re.I), lambda _m: {}),
    ("refresh", re.compile(r"^refresh(?:\s+(?:the\s+)?page)?$", re.I), lambda _m: {}),

    ("open_app", re.compile(r"^(?:open|launch|start)\s+(?:the\s+)?(?P<app>[A-Za-z0-9][A-Za-z0-9 .+\-_]{1,40})$", re.I),
     lambda m: {"app_name": m.group("app").strip()}),

    ("scroll", re.compile(r"^scroll\s+(?P<dir>up|down|left|right)(?:\s+(?:by\s+)?(?P<amt>\d+))?$", re.I),
     lambda m: {"direction": m.group("dir").lower(), "amount": max(1, min(20, int(m.group("amt") or 3)))}),
    ("scroll", re.compile(r"^page\s+(?P<dir>up|down)$", re.I),
     lambda m: {"direction": m.group("dir").lower(), "amount": 5}),

    ("media_play_pause", re.compile(r"^(?:play|pause|resume|play\s*/?\s*pause)(?:\s+(?:the\s+)?(?:music|video|media))?$", re.I), lambda _m: {}),
    ("media_next", re.compile(r"^(?:next\s+(?:song|track)|skip(?:\s+(?:this\s+)?(?:song|track))?)$", re.I), lambda _m: {}),
    ("media_prev", re.compile(r"^(?:previous|prev)\s+(?:song|track)$", re.I), lambda _m: {}),
    ("volume_mute", re.compile(r"^mute(?:\s+(?:the\s+)?(?:volume|audio|sound))?$", re.I), lambda _m: {}),
    ("volume_unmute", re.compile(r"^unmute(?:\s+(?:the\s+)?(?:volume|audio|sound))?$", re.I), lambda _m: {}),
    ("volume_up", re.compile(r"^(?:volume\s+up|turn\s+(?:the\s+)?volume\s+up)$", re.I), lambda _m: {}),
    ("volume_down", re.compile(r"^(?:volume\s+down|turn\s+(?:the\s+)?volume\s+down)$", re.I), lambda _m: {}),
    ("volume_set", re.compile(r"^(?:set\s+)?volume\s+(?:to\s+)?(?P<val>\d{1,3})\s*%?$", re.I),
     lambda m: {"level": max(0, min(100, int(m.group("val"))))}),
]


@dataclass(frozen=True)
class FastAction:
    kind: str
    args: dict[str, Any]
    requires_confirm: bool = False


@dataclass(frozen=True)
class FastResult:
    handled: bool
    ok: bool
    kind: str
    detail: str
    latency_ms: float
    requires_confirm: bool = False


def _clean(text: str) -> str:
    s = " ".join(str(text or "").strip().split())
    if not s or len(s) > 120:
        return ""
    s = _LEAD_RE.sub("", s)
    s = _TAIL_RE.sub("", s)
    return s.strip()


def _is_known_or_valid_app(spoken: str) -> bool:
    """Validate app target without spawning a shell."""
    name = spoken.strip()
    if not name or _BAD_APP_CHARS.search(name):
        return False
    # Reject compound instructions ("open Chrome and go to YouTube").
    if _MULTI_CLAUSE_RE.search(name):
        return False
    # Reject tab/shortcut/screen phrases ("a new tab in this Chrome screen", row #563).
    if _NON_APP_WORDS_RE.search(name) or len(name.split()) > 3:
        return False
    # Reject bare domains/URLs (those belong to browser_control, not open_app).
    if re.search(r"\.(?:com|org|net|io|dev|edu|gov|co|in|uk)\b", name, re.I):
        return False
    low = name.lower()
    if low in appidentity.ALIASES:
        return True
    launcher = appidentity.launcher_name(name)
    if launcher != name:
        return True
    if shutil.which(name) or shutil.which(f"{name}.exe"):
        return True
    if appidentity.running(name, include_self=True):
        return True
    return False


def _is_valid_window_target(raw_target: str, *, is_hide: bool = False) -> bool:
    """Validate single-command window target; reject compound/unsafe phrases."""
    t = raw_target.strip()
    if not t:
        return True
    if _BAD_APP_CHARS.search(t):
        return False
    # Reject compound instructions ("minimize PowerShell and open Chrome").
    if _MULTI_CLAUSE_RE.search(t):
        return False
    if is_hide and _NON_WINDOW_HIDE_RE.search(t):
        return False
    return True


def match(text: str) -> Optional[FastAction]:
    """Match an unambiguous single desktop command, or return None.

    Returning None signals the caller to fall back to the existing LLM layer.
    """
    cleaned = _clean(text)
    if not cleaned:
        return None
    has_non_close_hint = bool(_NON_CLOSE_GUARD_RE.search(cleaned))
    for kind, pattern, extractor in _PATTERNS:
        m = pattern.fullmatch(cleaned)
        if not m:
            continue
        # Strict negative guard: minimize/hide/shrink/maximize/restore never trigger close.
        if has_non_close_hint and kind in ("close_tab", "close_named_tab", "close_window"):
            continue
        args = extractor(m)
        if kind == "open_site":
            from core.ultron import window_ctrl
            site = str(args.get("site", "") or "").lower()
            if site not in window_ctrl.SITE_URLS:
                continue
            args["url"] = window_ctrl.SITE_URLS[site]
        elif kind == "close_named_tab":
            site = str(args.get("site", "") or "").strip().lower()
            if site in ("this", "the", "that", "one", "active", "current", "first", "last"):
                continue
            args["site"] = site
        elif kind in ("minimize_window", "maximize_window", "restore_window", "focus_window"):
            raw_tgt = str(args.get("target", "") or "")
            is_hide = cleaned.lower().startswith("hide")
            if not _is_valid_window_target(raw_tgt, is_hide=is_hide):
                return None
            # Reject "focus window" / "switch to window" without a named target (use switch_window).
            if kind == "focus_window":
                from core.ultron import window_ctrl
                if not window_ctrl.normalize_target(raw_tgt):
                    return None
                args["target"] = window_ctrl.normalize_target(raw_tgt)
            else:
                from core.ultron import window_ctrl
                args["target"] = window_ctrl.normalize_target(raw_tgt)
        elif kind == "open_app":
            app_name = str(args.get("app_name", "") or "").strip()
            if app_name.lower() in ("window", "it", "this", "tab", "this window") or app_name.lower().startswith("this "):
                return None
            if not _is_known_or_valid_app(app_name):
                return None
        return FastAction(
            kind=kind,
            args=args,
            requires_confirm=(kind in _CONFIRM_ACTIONS),
        )
    return None


def _exec_shortcut(keys: str, *, fast_mode: bool = True) -> tuple[bool, str]:
    res = screenact.press(keys)
    return bool(res.ok), str(res)


def _exec_settings(fn_name: str, *args: Any) -> tuple[bool, str]:
    from actions import computer_settings
    fn = getattr(computer_settings, fn_name, None)
    if not callable(fn):
        return False, f"helper '{fn_name}' unavailable"
    fn(*args)
    return True, f"{fn_name} executed"


def _record_audit(
    audit_log: Any,
    action: FastAction,
    outcome: str,
    detail: str,
    latency_ms: float,
    *,
    safety_level: str = "allow",
    confirm_outcome: str = "none",
) -> None:
    try:
        from core.ultron import audit
        log = audit_log if audit_log is not None else audit.get_audit_log()
        log.record(
            f"fastpath:{action.kind}",
            mode="fastpath",
            origin="fastpath",
            safety_level=safety_level,
            confirm_tier=("standard" if action.requires_confirm else "none"),
            confirm_outcome=confirm_outcome,
            target_summary=str(action.args.get("app_name") or action.kind)[:120],
            args=action.args,
            outcome=outcome,
            latency_ms=latency_ms,
            error="" if outcome in ("ok", "success") else detail[:200],
        )
    except Exception:
        pass


def execute(
    action: FastAction,
    *,
    player=None,
    audit_log: Any = None,
    record_audit: bool = True,
) -> FastResult:
    """Execute a validated FastAction safely, measuring dispatch latency and auditing once."""
    t0 = time.perf_counter()

    def _ms() -> float:
        return round((time.perf_counter() - t0) * 1000.0, 3)

    def _finish(handled: bool, ok: bool, detail: str, *, req_confirm: bool = False,
                outcome: str = "", level: str = "allow", c_out: str = "none") -> FastResult:
        ms = _ms()
        if record_audit:
            st = outcome or ("success" if ok else "failed")
            _record_audit(audit_log, action, st, detail, ms, safety_level=level, confirm_outcome=c_out)
        return FastResult(handled, ok, action.kind, detail, ms, requires_confirm=req_confirm)

    if action.requires_confirm:
        return _finish(
            True, False, f"confirmation required before '{action.kind}'",
            req_confirm=True, outcome="confirm_pending", level="standard", c_out="pending",
        )

    if screenact.is_halted():
        return _finish(True, False, "aborted by emergency stop", outcome="cancelled", level="firm")

    # Acquire brief ULTRON lease if idle/allowed; never collide with another active owner.
    with input_arbitrator.lease(input_arbitrator.OWNER_ULTRON, allow_preempt=True) as granted:
        if not granted:
            return _finish(True, False, "input lease unavailable", outcome="blocked", level="standard")
        try:
            k = action.kind
            if k == "open_site":
                from core.ultron import window_ctrl
                wres = window_ctrl.open_url_in_chrome(
                    str(action.args.get("url", "") or ""),
                    site_hint=str(action.args.get("site", "") or ""),
                )
                return _finish(
                    True, bool(wres.ok),
                    wres.detail or wres.error,
                    outcome=("success" if wres.ok else "failed"),
                )

            if k == "close_named_tab":
                from core.ultron import window_ctrl
                wres = window_ctrl.close_matching_tab(
                    str(action.args.get("site", "") or ""),
                    browser_hint=str(action.args.get("browser", "chrome") or "chrome"),
                )
                return _finish(
                    True, bool(wres.ok),
                    wres.detail or wres.error,
                    outcome=("success" if wres.ok else "failed"),
                )

            if k in ("minimize_window", "maximize_window", "restore_window", "focus_window"):
                from core.ultron import window_ctrl
                fn = getattr(window_ctrl, k)
                wres = fn(str(action.args.get("target", "") or ""))
                return _finish(
                    True, bool(wres.ok),
                    wres.detail or wres.error,
                    outcome=("success" if wres.ok else "failed"),
                )

            if k == "open_app":
                from actions.open_app import open_app
                res_str = open_app({"app_name": action.args["app_name"]}, player=player)
                ok = not str(res_str).startswith("status=failed")
                return _finish(True, ok, str(res_str))

            if k == "scroll":
                res = screenact.scroll(
                    direction=action.args["direction"],
                    amount=action.args["amount"],
                )
                st = "success" if res.ok else ("cancelled" if screenact.is_halted() else "failed")
                return _finish(True, bool(res.ok), str(res), outcome=st)

            key_map = {
                "next_tab": "ctrl+tab",
                "prev_tab": "ctrl+shift+tab",
                "new_tab": "ctrl+t",
                "switch_window": "alt+tab",
                "go_back": "alt+left",
                "go_forward": "alt+right",
                "refresh": "f5",
            }
            if k in key_map:
                ok, detail = _exec_shortcut(key_map[k])
                st = "success" if ok else ("cancelled" if screenact.is_halted() else "failed")
                return _finish(True, ok, detail, outcome=st)

            settings_map = {
                "media_play_pause": ("media_play_pause", ()),
                "media_next": ("media_next", ()),
                "media_prev": ("media_previous", ()),
                "volume_mute": ("volume_mute", ()),
                "volume_unmute": ("volume_unmute", ()),
                "volume_up": ("volume_up", ()),
                "volume_down": ("volume_down", ()),
                "volume_set": ("volume_set", (action.args["level"],)),
            }
            if k in settings_map:
                fn_name, fn_args = settings_map[k]
                ok, detail = _exec_settings(fn_name, *fn_args)
                return _finish(True, ok, detail)

            return _finish(False, False, f"unsupported fastpath '{k}'")
        except Exception as e:
            return _finish(True, False, f"{type(e).__name__}: {e}")


def try_dispatch(
    text: str,
    *,
    player=None,
    audit_log: Any = None,
    record_audit: bool = True,
) -> Optional[FastResult]:
    """Match and execute in one call; returns None when fallback to LLM is needed."""
    action = match(text)
    if action is None:
        return None
    return execute(action, player=player, audit_log=audit_log, record_audit=record_audit)
