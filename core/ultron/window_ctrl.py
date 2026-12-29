"""
core/ultron/window_ctrl.py — Deterministic Win32 window-state control.

Targets windows by matched HWND (never by pixel guessing or clicking title-bar
caption buttons). Verifies state transitions via Win32 predicates:
  - minimize: ShowWindow(hwnd, SW_MINIMIZE) -> IsIconic(hwnd)
  - maximize: ShowWindow(hwnd, SW_MAXIMIZE) -> IsZoomed(hwnd)
  - restore:  ShowWindow(hwnd, SW_RESTORE)  -> not IsIconic(hwnd)
  - focus:    ShowWindow(SW_RESTORE) if iconic -> SetForegroundWindow(hwnd)
  - close:    ONLY when explicitly confirmed; posts WM_CLOSE (never TerminateProcess)

Protects against accidental self-window actions: Vision's own HUD window is
never targeted unless the caller explicitly names it.

Zero Qt imports. Safe to call from any worker thread.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from core import appidentity

SW_MINIMIZE = 6
SW_MAXIMIZE = 3
SW_RESTORE = 9
WM_CLOSE = 0x0010

# Well-known site shortcuts mapped directly to canonical HTTPS URLs.
SITE_URLS: dict[str, str] = {
    "youtube": "https://www.youtube.com/",
    "gmail": "https://mail.google.com/",
    "google": "https://www.google.com/",
    "github": "https://github.com/",
    "chatgpt": "https://chatgpt.com/",
    "gemini": "https://gemini.google.com/",
    "reddit": "https://www.reddit.com/",
    "twitter": "https://x.com/",
    "x": "https://x.com/",
    "linkedin": "https://www.linkedin.com/",
    "netflix": "https://www.netflix.com/",
    "stackoverflow": "https://stackoverflow.com/",
    "drive": "https://drive.google.com/",
    "docs": "https://docs.google.com/",
    "calendar": "https://calendar.google.com/",
    "maps": "https://maps.google.com/",
    "amazon": "https://www.amazon.com/",
    "wikipedia": "https://www.wikipedia.org/",
}

_VERIFY_TIMEOUT_S = 0.20
_VERIFY_POLL_S = 0.015

# Extra synonyms for reliable window matching (especially voice STT variants).
_WINDOW_SYNONYMS: dict[str, tuple[str, ...]] = {
    "powershell": ("powershell", "windows powershell", "pwsh", "windowsterminal", "windows terminal"),
    "windows powershell": ("powershell", "windows powershell", "pwsh", "windowsterminal"),
    "pwsh": ("pwsh", "powershell", "windows powershell"),
    "terminal": ("windowsterminal", "windows terminal", "wt", "powershell", "cmd"),
    "cmd": ("cmd", "command prompt"),
    "command prompt": ("cmd", "command prompt"),
    "vscode": ("code", "visual studio code", "vscode"),
    "vs code": ("code", "visual studio code", "vscode"),
    "visual studio code": ("code", "visual studio code"),
    "chrome": ("chrome", "google chrome"),
    "edge": ("msedge", "microsoft edge", "edge"),
    "firefox": ("firefox", "mozilla firefox"),
    "brave": ("brave", "brave browser"),
    "explorer": ("explorer", "file explorer"),
    "file explorer": ("explorer", "file explorer"),
    "notepad": ("notepad",),
    "spotify": ("spotify",),
    "discord": ("discord",),
    "telegram": ("telegram",),
    "whatsapp": ("whatsapp",),
    "slack": ("slack",),
    "teams": ("teams", "ms-teams", "microsoft teams"),
    "word": ("winword", "microsoft word", "word"),
    "excel": ("excel", "microsoft excel"),
}

_ACTIVE_REF_TOKENS = frozenset({
    "", "it", "this", "that", "current", "active", "window",
    "this window", "that window", "current window", "active window",
    "the window", "the active window", "the current window",
    "screen", "the screen", "this app", "current app", "active app",
})

_LEAD_FILLER_RE = re.compile(r"^(?:the|this|that|my|a|an)\s+", re.I)
_TAIL_FILLER_RE = re.compile(r"\s+(?:window|app|application|program|terminal\s+window)$", re.I)
_SELF_NAMES = frozenset({"vision", "jarvis", "ultron", "hud", "assistant"})


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    pid: int
    process: str
    title: str
    is_iconic: bool = False
    is_zoomed: bool = False


@dataclass(frozen=True)
class WindowResult:
    ok: bool
    verified: bool
    action: str
    hwnd: int = 0
    title: str = ""
    process: str = ""
    detail: str = ""
    error: str = ""

    def __bool__(self) -> bool:
        return self.ok


# ── Native Win32 backend (64-bit safe ctypes) ────────────────────────────────
def _default_is_own_pid(pid: int) -> bool:
    try:
        from core import screenview
        return bool(screenview.is_own_pid(pid))
    except Exception:
        return pid == os.getpid()


def _default_fg_hwnd() -> int:
    if os.name != "nt":
        return 0
    try:
        import ctypes
        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def _default_is_iconic(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.IsIconic(ctypes.c_void_p(int(hwnd))))
    except Exception:
        return False


def _default_is_zoomed(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.IsZoomed(ctypes.c_void_p(int(hwnd))))
    except Exception:
        return False


def _default_show_window(hwnd: int, cmd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.ShowWindow(ctypes.c_void_p(int(hwnd)), int(cmd))
        return True
    except Exception:
        return False


def _default_set_foreground(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        h = ctypes.c_void_p(int(hwnd))
        if user32.SetForegroundWindow(h):
            return True
        # Safe AttachThreadInput fallback when Windows blocks direct focus stealing.
        fg = user32.GetForegroundWindow()
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
        try:
            user32.BringWindowToTop(h)
            user32.SetForegroundWindow(h)
        finally:
            if attached:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
        return int(user32.GetForegroundWindow() or 0) == int(hwnd)
    except Exception:
        return False


def _default_post_close(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.PostMessageW(ctypes.c_void_p(int(hwnd)), WM_CLOSE, 0, 0))
    except Exception:
        return False


def _default_enum_windows() -> list[WindowInfo]:
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[WindowInfo] = []
    proc_names: dict[int, str] = {}

    callback_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _visit(hwnd, _lparam) -> bool:
        try:
            h_int = int(hwnd or 0)
            if not h_int or not user32.IsWindowVisible(hwnd):
                return True
            length = int(user32.GetWindowTextLengthW(hwnd) or 0)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = (buf.value or "").strip()
            if not title:
                return True
            pid_val = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
            pid = int(pid_val.value)
            if pid not in proc_names:
                try:
                    import psutil
                    proc_names[pid] = psutil.Process(pid).name()
                except Exception:
                    proc_names[pid] = ""
            found.append(WindowInfo(
                hwnd=h_int,
                pid=pid,
                process=proc_names[pid],
                title=title,
                is_iconic=bool(user32.IsIconic(hwnd)),
                is_zoomed=bool(user32.IsZoomed(hwnd)),
            ))
        except Exception:
            pass
        return True

    user32.EnumWindows(callback_t(_visit), 0)
    return found


# ── Normalization & strict window matching ───────────────────────────────────
def _norm_space(raw: str) -> str:
    """Casefold and collapse punctuation/whitespace while preserving word boundaries."""
    s = " ".join(str(raw or "").strip().split()).strip(".,!?")
    if not s:
        return ""
    tokens = [appidentity.fold(tok) for tok in re.split(r"[\s_\-]+", s)]
    return " ".join(t for t in tokens if t)


def normalize_target(raw: str) -> str:
    """Strip voice filler words ('the PowerShell window' -> 'powershell')."""
    s_low = _norm_space(raw)
    if not s_low or s_low in _ACTIVE_REF_TOKENS:
        return ""
    # Strip repeated leading filler and trailing 'window'/'app'.
    for _ in range(2):
        s_low = _LEAD_FILLER_RE.sub("", s_low).strip()
        s_low = _TAIL_FILLER_RE.sub("", s_low).strip()
    if s_low in _ACTIVE_REF_TOKENS:
        return ""
    return s_low


def _is_explicit_self_target(norm_target: str) -> bool:
    if not norm_target:
        return False
    tokens = set(re.findall(r"[a-z0-9]+", norm_target))
    return bool(tokens & _SELF_NAMES)


def _aliases_for(norm_target: str) -> list[str]:
    """Expand normalized target via synonyms and appidentity.ALIASES."""
    out: list[str] = [norm_target]
    if norm_target in _WINDOW_SYNONYMS:
        for syn in _WINDOW_SYNONYMS[norm_target]:
            s = _norm_space(syn)
            if s and s not in out:
                out.append(s)
    alias_hits = appidentity.ALIASES.get(norm_target) or ()
    if isinstance(alias_hits, str):
        alias_hits = (alias_hits,)
    for a in alias_hits:
        s = _norm_space(str(a).removesuffix(".exe"))
        if s and s not in out:
            out.append(s)
    return out


def _score_window(win: WindowInfo, aliases: list[str]) -> int:
    """Higher score = stronger exact match; 0 = no match."""
    proc_stem = _norm_space(str(win.process or "").removesuffix(".exe"))
    title_norm = _norm_space(win.title)
    proc_compact = appidentity.fold(proc_stem)
    title_compact = appidentity.fold(title_norm)
    best = 0
    for alias in aliases:
        if not alias:
            continue
        alias_compact = appidentity.fold(alias)
        if proc_stem and (proc_stem == alias or (alias_compact and proc_compact == alias_compact)):
            best = max(best, 100)
        elif title_norm and title_norm == alias:
            best = max(best, 95)
        elif proc_stem and re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", proc_stem):
            best = max(best, 85)
        elif title_norm and re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", title_norm):
            best = max(best, 75)
        elif len(alias_compact) >= 3 and proc_compact and alias_compact in proc_compact:
            best = max(best, 55)
        elif len(alias_compact) >= 3 and title_compact and alias_compact in title_compact:
            best = max(best, 40)
    return best


def resolve_window(
    target: str = "",
    *,
    windows: Optional[list[WindowInfo]] = None,
    fg_hwnd: Optional[int] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    fg_fn: Callable[[], int] = _default_fg_hwnd,
    is_own_pid_fn: Callable[[int], bool] = _default_is_own_pid,
) -> tuple[Optional[WindowInfo], str]:
    """Resolve target to a single verified WindowInfo, or (None, honest_reason)."""
    norm = normalize_target(target)
    allow_self = _is_explicit_self_target(norm)
    wins = windows if windows is not None else enum_windows_fn()
    active_hwnd = int(fg_hwnd if fg_hwnd is not None else fg_fn())

    if not wins:
        return None, "no visible top-level windows found"

    # Case 1: Active/current foreground window ("minimize", "minimize this window").
    if not norm:
        for w in wins:
            if active_hwnd and w.hwnd == active_hwnd:
                if is_own_pid_fn(w.pid) and not allow_self:
                    return None, "refusing to act on VISION's own window unless explicitly named"
                return w, ""
        return None, "could not identify the active foreground window"

    # Case 2: Named window ("minimize the PowerShell", "maximize notepad").
    aliases = _aliases_for(norm)
    scored: list[tuple[int, int, WindowInfo]] = []
    for w in wins:
        if is_own_pid_fn(w.pid) and not allow_self:
            continue
        score = _score_window(w, aliases)
        if score > 0:
            is_fg = 1 if (active_hwnd and w.hwnd == active_hwnd) else 0
            scored.append((score, is_fg, w))

    if not scored:
        return None, f"no visible window matched {norm!r}"

    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    top_score = scored[0][0]
    top_matches = [t for t in scored if t[0] == top_score]

    # Prefer foreground window if tied among matching windows.
    fg_hits = [t[2] for t in top_matches if t[1] == 1]
    if len(fg_hits) == 1:
        return fg_hits[0], ""

    # Refuse ambiguous ties across distinct processes unless one is foreground or exact match.
    if len(top_matches) > 1:
        procs = {_norm_space(str(t[2].process or "").removesuffix(".exe")) for t in top_matches}
        if len(procs) > 1 and top_score < 95:
            titles = ", ".join(repr(t[2].title[:40]) for t in top_matches[:3])
            return None, f"ambiguous window target {norm!r} matched multiple windows: {titles}"

    return top_matches[0][2], ""


# ── Deterministic window actions ─────────────────────────────────────────────
def _wait_pred(pred: Callable[[], bool], timeout_s: float = _VERIFY_TIMEOUT_S) -> bool:
    deadline = time.monotonic() + max(0.0, float(timeout_s))
    while True:
        if pred():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(_VERIFY_POLL_S)


def minimize_window(
    target: str = "",
    *,
    windows: Optional[list[WindowInfo]] = None,
    fg_hwnd: Optional[int] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    fg_fn: Callable[[], int] = _default_fg_hwnd,
    show_window_fn: Callable[[int, int], bool] = _default_show_window,
    is_iconic_fn: Callable[[int], bool] = _default_is_iconic,
    is_own_pid_fn: Callable[[int], bool] = _default_is_own_pid,
) -> WindowResult:
    win, err = resolve_window(
        target, windows=windows, fg_hwnd=fg_hwnd,
        enum_windows_fn=enum_windows_fn, fg_fn=fg_fn, is_own_pid_fn=is_own_pid_fn,
    )
    if win is None:
        return WindowResult(False, False, "minimize_window", error=err, detail=err)

    if is_iconic_fn(win.hwnd):
        return WindowResult(
            True, True, "minimize_window",
            hwnd=win.hwnd, title=win.title, process=win.process,
            detail=f"already minimized: {win.title!r} (hwnd={win.hwnd})",
        )

    sent = bool(show_window_fn(win.hwnd, SW_MINIMIZE))
    if not sent:
        return WindowResult(
            False, False, "minimize_window",
            hwnd=win.hwnd, title=win.title, process=win.process,
            error=f"ShowWindow(SW_MINIMIZE) failed for hwnd={win.hwnd}",
        )

    verified = _wait_pred(lambda: bool(is_iconic_fn(win.hwnd)))
    return WindowResult(
        ok=verified,
        verified=verified,
        action="minimize_window",
        hwnd=win.hwnd,
        title=win.title,
        process=win.process,
        detail=(
            f"minimized {win.title!r} (hwnd={win.hwnd}, verified=IsIconic)"
            if verified
            else f"requested minimize on {win.title!r} (hwnd={win.hwnd}) but IsIconic=False"
        ),
        error="" if verified else "window did not transition to minimized state",
    )


def maximize_window(
    target: str = "",
    *,
    windows: Optional[list[WindowInfo]] = None,
    fg_hwnd: Optional[int] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    fg_fn: Callable[[], int] = _default_fg_hwnd,
    show_window_fn: Callable[[int, int], bool] = _default_show_window,
    is_zoomed_fn: Callable[[int], bool] = _default_is_zoomed,
    is_own_pid_fn: Callable[[int], bool] = _default_is_own_pid,
) -> WindowResult:
    win, err = resolve_window(
        target, windows=windows, fg_hwnd=fg_hwnd,
        enum_windows_fn=enum_windows_fn, fg_fn=fg_fn, is_own_pid_fn=is_own_pid_fn,
    )
    if win is None:
        return WindowResult(False, False, "maximize_window", error=err, detail=err)

    sent = bool(show_window_fn(win.hwnd, SW_MAXIMIZE))
    if not sent:
        return WindowResult(
            False, False, "maximize_window",
            hwnd=win.hwnd, title=win.title, process=win.process,
            error=f"ShowWindow(SW_MAXIMIZE) failed for hwnd={win.hwnd}",
        )
    verified = _wait_pred(lambda: bool(is_zoomed_fn(win.hwnd)))
    return WindowResult(
        ok=verified,
        verified=verified,
        action="maximize_window",
        hwnd=win.hwnd,
        title=win.title,
        process=win.process,
        detail=(
            f"maximized {win.title!r} (hwnd={win.hwnd}, verified=IsZoomed)"
            if verified
            else f"requested maximize on {win.title!r} (hwnd={win.hwnd}) but IsZoomed=False"
        ),
        error="" if verified else "window did not transition to maximized state",
    )


def restore_window(
    target: str = "",
    *,
    windows: Optional[list[WindowInfo]] = None,
    fg_hwnd: Optional[int] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    fg_fn: Callable[[], int] = _default_fg_hwnd,
    show_window_fn: Callable[[int, int], bool] = _default_show_window,
    is_iconic_fn: Callable[[int], bool] = _default_is_iconic,
    is_own_pid_fn: Callable[[int], bool] = _default_is_own_pid,
) -> WindowResult:
    win, err = resolve_window(
        target, windows=windows, fg_hwnd=fg_hwnd,
        enum_windows_fn=enum_windows_fn, fg_fn=fg_fn, is_own_pid_fn=is_own_pid_fn,
    )
    if win is None:
        return WindowResult(False, False, "restore_window", error=err, detail=err)

    sent = bool(show_window_fn(win.hwnd, SW_RESTORE))
    if not sent:
        return WindowResult(
            False, False, "restore_window",
            hwnd=win.hwnd, title=win.title, process=win.process,
            error=f"ShowWindow(SW_RESTORE) failed for hwnd={win.hwnd}",
        )
    verified = _wait_pred(lambda: not bool(is_iconic_fn(win.hwnd)))
    return WindowResult(
        ok=verified,
        verified=verified,
        action="restore_window",
        hwnd=win.hwnd,
        title=win.title,
        process=win.process,
        detail=(
            f"restored {win.title!r} (hwnd={win.hwnd})"
            if verified
            else f"requested restore on {win.title!r} (hwnd={win.hwnd}) but IsIconic=True"
        ),
        error="" if verified else "window remained minimized after restore",
    )


def focus_window(
    target: str = "",
    *,
    windows: Optional[list[WindowInfo]] = None,
    fg_hwnd: Optional[int] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    fg_fn: Callable[[], int] = _default_fg_hwnd,
    show_window_fn: Callable[[int, int], bool] = _default_show_window,
    is_iconic_fn: Callable[[int], bool] = _default_is_iconic,
    set_fg_fn: Callable[[int], bool] = _default_set_foreground,
    is_own_pid_fn: Callable[[int], bool] = _default_is_own_pid,
) -> WindowResult:
    win, err = resolve_window(
        target, windows=windows, fg_hwnd=fg_hwnd,
        enum_windows_fn=enum_windows_fn, fg_fn=fg_fn, is_own_pid_fn=is_own_pid_fn,
    )
    if win is None:
        return WindowResult(False, False, "focus_window", error=err, detail=err)

    if is_iconic_fn(win.hwnd):
        show_window_fn(win.hwnd, SW_RESTORE)
    set_fg_fn(win.hwnd)
    verified = _wait_pred(lambda: int(fg_fn() or 0) == win.hwnd)
    return WindowResult(
        ok=True,
        verified=verified,
        action="focus_window",
        hwnd=win.hwnd,
        title=win.title,
        process=win.process,
        detail=(
            f"focused {win.title!r} (hwnd={win.hwnd})"
            if verified
            else f"requested focus on {win.title!r} (hwnd={win.hwnd}, foreground unverified)"
        ),
    )


def close_window(
    target: str = "",
    *,
    confirmed: bool = False,
    windows: Optional[list[WindowInfo]] = None,
    fg_hwnd: Optional[int] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    fg_fn: Callable[[], int] = _default_fg_hwnd,
    post_close_fn: Callable[[int], bool] = _default_post_close,
    is_own_pid_fn: Callable[[int], bool] = _default_is_own_pid,
) -> WindowResult:
    """Graceful WM_CLOSE — strictly requires confirmed=True."""
    if not confirmed:
        return WindowResult(
            False, False, "close_window",
            error="confirmation required before closing a window",
            detail="refused unconfirmed close_window",
        )
    win, err = resolve_window(
        target, windows=windows, fg_hwnd=fg_hwnd,
        enum_windows_fn=enum_windows_fn, fg_fn=fg_fn, is_own_pid_fn=is_own_pid_fn,
    )
    if win is None:
        return WindowResult(False, False, "close_window", error=err, detail=err)

    sent = bool(post_close_fn(win.hwnd))
    return WindowResult(
        ok=sent,
        verified=False,
        action="close_window",
        hwnd=win.hwnd,
        title=win.title,
        process=win.process,
        detail=f"posted WM_CLOSE to {win.title!r} (hwnd={win.hwnd})" if sent else f"WM_CLOSE failed for hwnd={win.hwnd}",
        error="" if sent else "PostMessageW(WM_CLOSE) failed",
    )


# ── Browser reuse & UIA TabItemControl helpers ──────────────────────────────
_BROWSER_PROCS = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe")


def _safe_http_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\x00")):
        return ""
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return raw


def find_chrome_exe() -> str:
    """Locate Google Chrome executable directly (never falls back to Edge)."""
    for cand in ("chrome.exe", "chrome", "google-chrome"):
        hit = shutil.which(cand)
        if hit and Path(hit).is_file():
            return hit
    if os.name == "nt":
        roots = [
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for root in roots:
            if not root:
                continue
            p = Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if p.is_file():
                return str(p)
    return ""


def is_chrome_running(
    *,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
) -> bool:
    """True when at least one visible Chrome window is currently running."""
    try:
        wins = enum_windows_fn()
        return any(str(w.process or "").lower() == "chrome.exe" for w in wins)
    except Exception:
        return False


def _default_find_tabs_uia(hwnd: int) -> list[dict]:
    """Read visible TabItemControl items for a browser window via UIA (never raises)."""
    if os.name != "nt" or not hwnd:
        return []
    tabs: list[dict] = []
    try:
        from pywinauto.uia_defines import IUIA
        iu = IUIA().iuia
        root = iu.ElementFromHandle(int(hwnd))
        if not root:
            return []
        cond = iu.CreatePropertyCondition(30003, 50019)  # UIA_TabItemControlTypeId = 50019
        arr = root.FindAll(4, cond)  # TreeScope_Descendants = 4
        if not arr:
            return []
        for i in range(min(int(arr.Length), 60)):
            el = arr.GetElement(i)
            name = str(el.CurrentName or "").strip()
            if not name:
                continue
            r = el.CurrentBoundingRectangle
            l, t, w, h = int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)
            if w > 0 and h > 0:
                tabs.append({"name": name, "left": l, "top": t, "width": w, "height": h, "hwnd": int(hwnd)})
    except Exception:
        return []
    return tabs


def _default_click_tab(tab: dict) -> bool:
    """Click the center of a UIA TabItemControl rect using screenact."""
    try:
        from core import screenact
        cx = int(tab["left"]) + int(tab["width"]) // 2
        cy = int(tab["top"]) + int(tab["height"]) // 2
        res = screenact.click(screenact.Point(cx, cy, origin="element", label=str(tab.get("name", ""))), fast_mode=True)
        return bool(res.ok)
    except Exception:
        return False


def _default_press_ctrl_w() -> bool:
    try:
        from core import screenact
        res = screenact.press("ctrl+w")
        return bool(res.ok)
    except Exception:
        return False


def _default_window_title(hwnd: int) -> str:
    if os.name != "nt" or not hwnd:
        return ""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        h = ctypes.c_void_p(int(hwnd))
        length = int(user32.GetWindowTextLengthW(h) or 0)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(h, buf, length + 1)
        return (buf.value or "").strip()
    except Exception:
        return ""


def _default_launch_chrome(exe: str, url: str) -> bool:
    """Launch chrome.exe with URL directly (no --new-window, no shell, no Edge fallback)."""
    try:
        kwargs: dict = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen([exe, url], **kwargs)
        return True
    except Exception:
        return False


def _match_tab(tabs: list[dict], hint: str) -> Optional[dict]:
    """Find best matching TabItemControl by exact or word-boundary match."""
    norm_hint = _norm_space(hint)
    if not norm_hint or not tabs:
        return None
    for t in tabs:
        if _norm_space(t.get("name", "")) == norm_hint:
            return t
    pat = re.compile(rf"(?<![a-z0-9]){re.escape(norm_hint)}(?![a-z0-9])")
    for t in tabs:
        if pat.search(_norm_space(t.get("name", ""))):
            return t
    if len(norm_hint) >= 3:
        compact = appidentity.fold(norm_hint)
        for t in tabs:
            if compact and compact in appidentity.fold(t.get("name", "")):
                return t
    return None


def open_url_in_chrome(
    url: str,
    *,
    site_hint: str = "",
    windows: Optional[list[WindowInfo]] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    find_tabs_fn: Callable[[int], list[dict]] = _default_find_tabs_uia,
    focus_fn: Optional[Callable[[int], bool]] = None,
    click_tab_fn: Callable[[dict], bool] = _default_click_tab,
    find_chrome_fn: Callable[[], str] = find_chrome_exe,
    launch_fn: Callable[[str, str], bool] = _default_launch_chrome,
    show_window_fn: Callable[[int, int], bool] = _default_show_window,
    is_iconic_fn: Callable[[int], bool] = _default_is_iconic,
    set_fg_fn: Callable[[int], bool] = _default_set_foreground,
) -> WindowResult:
    """Open URL in existing Chrome (switch to matching tab first; never Edge / --new-window)."""
    safe_url = _safe_http_url(url)
    if not safe_url:
        return WindowResult(False, False, "open_in_chrome", error=f"unsafe or invalid URL: {url!r}")

    hint = _norm_space(site_hint)
    if not hint:
        host = (urlparse(safe_url).hostname or "").lower().removeprefix("www.")
        hint = host.split(".")[0] if host else ""

    wins = windows if windows is not None else enum_windows_fn()
    chrome_wins = [w for w in wins if str(w.process or "").lower() == "chrome.exe"]

    def _activate(hwnd: int) -> bool:
        if focus_fn is not None:
            return bool(focus_fn(hwnd))
        if is_iconic_fn(hwnd):
            show_window_fn(hwnd, SW_RESTORE)
        return bool(set_fg_fn(hwnd))

    # 1. Chrome already running? Check for an existing matching tab first to avoid duplicates.
    if chrome_wins and hint:
        for w in chrome_wins:
            tabs = find_tabs_fn(w.hwnd)
            matched = _match_tab(tabs, hint)
            if matched is not None:
                _activate(w.hwnd)
                clicked = bool(click_tab_fn(matched))
                return WindowResult(
                    ok=clicked,
                    verified=clicked,
                    action="switch_tab",
                    hwnd=w.hwnd,
                    title=str(matched.get("name", "")),
                    process="chrome.exe",
                    detail=f"switched to existing tab {matched.get('name')!r} in Chrome (hwnd={w.hwnd})",
                    error="" if clicked else "failed to activate existing tab",
                )
            # Window title itself already matches the site? Just raise Chrome.
            if _norm_space(hint) in _norm_space(w.title):
                _activate(w.hwnd)
                return WindowResult(
                    ok=True,
                    verified=True,
                    action="switch_tab",
                    hwnd=w.hwnd,
                    title=w.title,
                    process="chrome.exe",
                    detail=f"focused existing Chrome window on {w.title!r} (hwnd={w.hwnd})",
                )

    # 2. Invoke chrome.exe directly with URL (opens a new tab inside existing Chrome, zero Edge).
    exe = find_chrome_fn()
    if not exe:
        return WindowResult(
            False, False, "open_in_chrome",
            error="Google Chrome executable not found (refusing Edge fallback)",
            detail="chrome.exe not found",
        )
    if chrome_wins:
        _activate(chrome_wins[0].hwnd)
    launched = bool(launch_fn(exe, safe_url))
    return WindowResult(
        ok=launched,
        verified=False,
        action="open_in_chrome",
        hwnd=chrome_wins[0].hwnd if chrome_wins else 0,
        process="chrome.exe",
        detail=(
            f"opened {safe_url} as new tab in existing Chrome"
            if (launched and chrome_wins)
            else (f"launched Chrome with {safe_url}" if launched else f"failed to launch {exe}")
        ),
        error="" if launched else "failed to invoke chrome.exe",
    )


def close_matching_tab(
    target_site: str,
    *,
    browser_hint: str = "chrome",
    windows: Optional[list[WindowInfo]] = None,
    enum_windows_fn: Callable[[], list[WindowInfo]] = _default_enum_windows,
    find_tabs_fn: Callable[[int], list[dict]] = _default_find_tabs_uia,
    focus_fn: Optional[Callable[[int], bool]] = None,
    click_tab_fn: Callable[[dict], bool] = _default_click_tab,
    title_fn: Callable[[int], str] = _default_window_title,
    press_fn: Callable[[], bool] = _default_press_ctrl_w,
    show_window_fn: Callable[[int, int], bool] = _default_show_window,
    is_iconic_fn: Callable[[int], bool] = _default_is_iconic,
    set_fg_fn: Callable[[int], bool] = _default_set_foreground,
) -> WindowResult:
    """Close ONLY the matching browser tab after focusing it and verifying title (never blind Ctrl+W)."""
    hint = _norm_space(target_site)
    if not hint:
        return WindowResult(False, False, "close_tab", error="no tab target name specified")

    wins = windows if windows is not None else enum_windows_fn()
    pref_proc = f"{_norm_space(browser_hint)}.exe" if browser_hint else ""
    browser_wins = [w for w in wins if str(w.process or "").lower() in _BROWSER_PROCS]
    if pref_proc:
        preferred = [w for w in browser_wins if str(w.process or "").lower() == pref_proc]
        others = [w for w in browser_wins if str(w.process or "").lower() != pref_proc]
        browser_wins = preferred + others

    if not browser_wins:
        return WindowResult(False, False, "close_tab", error=f"no running browser window found for tab {hint!r}")

    def _activate(hwnd: int) -> bool:
        if focus_fn is not None:
            return bool(focus_fn(hwnd))
        if is_iconic_fn(hwnd):
            show_window_fn(hwnd, SW_RESTORE)
        return bool(set_fg_fn(hwnd))

    # Locate the exact matching UIA TabItemControl first (never close blindly).
    matched_win: Optional[WindowInfo] = None
    matched_tab: Optional[dict] = None
    for w in browser_wins:
        tab = _match_tab(find_tabs_fn(w.hwnd), hint)
        if tab is not None:
            matched_win, matched_tab = w, tab
            break

    if matched_win is None:
        # Check if a visible browser window's active title directly matches the site.
        for w in browser_wins:
            if _norm_space(hint) in _norm_space(w.title):
                matched_win = w
                break

    if matched_win is None:
        return WindowResult(
            False, False, "close_tab",
            error=f"no tab matching {hint!r} found",
            detail=f"no tab matching {hint!r} found",
        )

    _activate(matched_win.hwnd)
    if matched_tab is not None:
        if not click_tab_fn(matched_tab):
            return WindowResult(
                False, False, "close_tab",
                hwnd=matched_win.hwnd,
                process=matched_win.process,
                error=f"failed to switch to tab matching {hint!r}",
            )

    # Verify active window/tab title actually matches target_site BEFORE sending Ctrl+W.
    hint_compact = appidentity.fold(hint)
    verified_title = _wait_pred(
        lambda: bool(hint_compact and hint_compact in appidentity.fold(title_fn(matched_win.hwnd))),
        timeout_s=0.30,
    )
    if not verified_title:
        return WindowResult(
            False, False, "close_tab",
            hwnd=matched_win.hwnd,
            title=title_fn(matched_win.hwnd),
            process=matched_win.process,
            error=f"refused to close tab: active tab title did not match {hint!r}",
            detail=f"refused to send Ctrl+W: active tab title did not match {hint!r}",
        )

    pressed = bool(press_fn())
    return WindowResult(
        ok=pressed,
        verified=pressed,
        action="close_tab",
        hwnd=matched_win.hwnd,
        title=title_fn(matched_win.hwnd),
        process=matched_win.process,
        detail=f"closed verified tab matching {hint!r} in {matched_win.process} (hwnd={matched_win.hwnd})" if pressed else "failed to send Ctrl+W",
        error="" if pressed else "Ctrl+W press failed",
    )
