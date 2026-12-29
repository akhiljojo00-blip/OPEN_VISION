"""scripts/run_benchmark.py — Single-exit-code acceptance benchmark for Mark-LVII-main.

Runs 5 automated gates against isolated temp config and temp AuditLog files
(never mutates config/api_keys.json or memory/ultron_audit.db):
  1. Compile Gate            (py_compile across project Python files)
  2. Regression Suite Gate   (test_pilot_mode, test_window_precision, test_browser_precision, test_ultron_*)
  3. Intent-Routing Matrix   (>= 100 realistic voice phrases, >= 98% exact, 0% critical misroutes, median < 50 ms)
  4. Headless Qt Smoke Gate  (QT_QPA_PLATFORM=offscreen MainWindow + UltronWorkspace sync)
  5. Safety & Defaults Gate  (temp-config defaults + static scan of automation paths)

Usage:
    C:\\Users\\akhil\\AppData\\Local\\Programs\\Python\\Python313\\python.exe scripts\\run_benchmark.py
"""
from __future__ import annotations

import ast
import os
import py_compile
import re
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Ensure stdout survives emoji/unicode prints on Windows consoles.
for _s in ("stdout", "stderr"):
    _stream = getattr(sys, _s, None)
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# ── Gate 1: Compile Gate ─────────────────────────────────────────────────────
def gate_compile() -> tuple[bool, str]:
    targets: list[Path] = []
    for single in ("main.py", "ui.py", "memory/config_manager.py"):
        p = ROOT / single
        if p.is_file():
            targets.append(p)
    for folder in ("core", "actions", "gui", "tests"):
        d = ROOT / folder
        if d.is_dir():
            for f in sorted(d.rglob("*.py")):
                if "__pycache__" not in f.parts:
                    targets.append(f)

    errors: list[str] = []
    for f in targets:
        try:
            py_compile.compile(str(f), doraise=True)
        except py_compile.PyCompileError as exc:
            errors.append(f"{f.relative_to(ROOT)}: {exc.msg}")
    if errors:
        return False, f"{len(errors)} compile error(s): " + " | ".join(errors[:5])
    return True, f"{len(targets)} files compiled cleanly"


# ── Gate 2: Regression Suite Gate (isolated temp AuditLog + temp config) ─────
def gate_regression_suite() -> tuple[bool, str]:
    from core import confirm, screenact
    from core.ultron import audit, stop as stop_mod

    test_files = sorted(
        f.stem for f in (ROOT / "tests").glob("test_ultron_*.py")
    )
    modules = [
        "tests.test_capability_closure",
        "tests.test_pilot_mode",
        "tests.test_window_precision",
        "tests.test_browser_precision",
        *[f"tests.{name}" for name in test_files],
    ]

    audit_db = ROOT / "memory" / "ultron_audit.db"
    before_stat = (audit_db.stat().st_size, audit_db.stat().st_mtime_ns) if audit_db.exists() else None

    with tempfile.TemporaryDirectory() as td:
        tmp_aud = audit.AuditLog(db_path=Path(td) / "bench_audit.db")
        try:
            with patch("core.ultron.audit.get_audit_log", return_value=tmp_aud), \
                 open(os.devnull, "w", encoding="utf-8") as devnull:
                loader = unittest.defaultTestLoader
                suite = loader.loadTestsFromNames(modules)
                runner = unittest.TextTestRunner(verbosity=0, stream=devnull)
                result = runner.run(suite)
        finally:
            confirm.clear_all()
            confirm.bind(None, None, None)
            screenact.set_halt_fn(None)
            try:
                stop_mod.get_stop_controller().reset()
            except Exception:
                pass
            tmp_aud.close()

    after_stat = (audit_db.stat().st_size, audit_db.stat().st_mtime_ns) if audit_db.exists() else None
    db_clean = before_stat == after_stat

    total = result.testsRun
    failed = len(result.failures)
    errored = len(result.errors)
    skipped = len(result.skipped)
    passed = total - failed - errored - skipped

    ok = (failed == 0 and errored == 0 and skipped == 0 and total > 0 and db_clean)
    detail = f"{passed}/{total} passed ({len(modules)} modules, failed={failed}, errors={errored}, skipped={skipped})"
    if not db_clean:
        detail += " [POLLUTED memory/ultron_audit.db!]"
    if failed or errored:
        bad_names = [t.id() for t, _ in (result.failures + result.errors)[:4]]
        detail += " | " + ", ".join(bad_names)
    return ok, detail


# ── Gate 3: Intent-Routing Accuracy Matrix (>= 40 phrases, >= 95%, 0% crit) ──
def gate_intent_matrix() -> tuple[bool, str]:
    from core.ultron import fastpath, safety, window_ctrl

    # (phrase, expected_kind_or_None, expected_target_or_None, check_type)
    # check_type: "fastpath" | "pilot_on" | "pilot_off" | "pilot_noop" | "honest_miss"
    cases: list[tuple[str, str | None, str | None, str]] = [
        # Window minimize (with fillers & synonyms)
        ("minimize the PowerShell", "minimize_window", "powershell", "fastpath"),
        ("minimize powershell window", "minimize_window", "powershell", "fastpath"),
        ("Please minimize the PowerShell window.", "minimize_window", "powershell", "fastpath"),
        ("minimize this window", "minimize_window", "", "fastpath"),
        ("minimize active window", "minimize_window", "", "fastpath"),
        ("minimize current window", "minimize_window", "", "fastpath"),
        ("minimize it", "minimize_window", "", "fastpath"),
        ("minimize", "minimize_window", "", "fastpath"),
        ("minimise edge", "minimize_window", "edge", "fastpath"),
        ("hide chrome", "minimize_window", "chrome", "fastpath"),
        ("shrink notepad", "minimize_window", "notepad", "fastpath"),
        ("send powershell to taskbar", "minimize_window", "powershell", "fastpath"),
        # Window maximize / restore / focus
        ("maximize notepad", "maximize_window", "notepad", "fastpath"),
        ("maximize the chrome window", "maximize_window", "chrome", "fastpath"),
        ("maximise the vscode window", "maximize_window", "vscode", "fastpath"),
        ("restore powershell", "restore_window", "powershell", "fastpath"),
        ("unminimize notepad", "restore_window", "notepad", "fastpath"),
        ("switch to powershell", "focus_window", "powershell", "fastpath"),
        ("focus chrome", "focus_window", "chrome", "fastpath"),
        ("bring up notepad", "focus_window", "notepad", "fastpath"),
        # Browser reuse & shortcuts
        ("open YouTube", "open_site", "youtube", "fastpath"),
        ("open the YouTube shortcut", "open_site", "youtube", "fastpath"),
        ("open gmail", "open_site", "gmail", "fastpath"),
        ("open github site", "open_site", "github", "fastpath"),
        ("open chatgpt", "open_site", "chatgpt", "fastpath"),
        ("open gemini", "open_site", "gemini", "fastpath"),
        ("open new tab", "new_tab", None, "fastpath"),
        ("next tab", "next_tab", None, "fastpath"),
        ("previous tab", "prev_tab", None, "fastpath"),
        ("go back", "go_back", None, "fastpath"),
        ("go forward", "go_forward", None, "fastpath"),
        ("refresh page", "refresh", None, "fastpath"),
        ("switch window", "switch_window", None, "fastpath"),
        # Single-tab close (strictly confirmed, never close_window/close_app)
        ("close the YouTube tab", "close_named_tab", "youtube", "fastpath"),
        ("close the youtube tab in chrome screen", "close_named_tab", "youtube", "fastpath"),
        ("close that github tab", "close_named_tab", "github", "fastpath"),
        ("close this tab", "close_tab", None, "fastpath"),
        ("close one tab", "close_tab", None, "fastpath"),
        # Desktop apps stay open_app (not hijacked by open_site)
        ("open Spotify", "open_app", "Spotify", "fastpath"),
        ("open WhatsApp", "open_app", "WhatsApp", "fastpath"),
        ("open Notepad", "open_app", "Notepad", "fastpath"),
        ("open Calculator", "open_app", "Calculator", "fastpath"),
        ("launch Chrome", "open_app", "Chrome", "fastpath"),
        ("start PowerShell", "open_app", "PowerShell", "fastpath"),
        # Window snap & show desktop (Tier 1)
        ("show desktop", "show_desktop", None, "fastpath"),
        ("show the desktop", "show_desktop", None, "fastpath"),
        ("minimize all", "show_desktop", None, "fastpath"),
        ("minimize all windows", "show_desktop", None, "fastpath"),
        ("hide all windows", "show_desktop", None, "fastpath"),
        ("snap left", "snap_left", None, "fastpath"),
        ("snap window left", "snap_left", None, "fastpath"),
        ("tile left", "snap_left", None, "fastpath"),
        ("snap right", "snap_right", None, "fastpath"),
        ("move window to the right", "snap_right", None, "fastpath"),
        ("tile right", "snap_right", None, "fastpath"),
        # Open URL / domains in existing Chrome (explicit scheme or go to/visit; bare "open github.com" stays rejected per test_ultron_fastpath)
        ("open github.com", None, None, "fastpath"),
        ("go to github.com", "open_url", None, "fastpath"),
        ("go to stackoverflow.com", "open_url", None, "fastpath"),
        ("open https://example.com", "open_url", None, "fastpath"),
        ("visit reddit.com", "open_url", None, "fastpath"),
        # Scroll extremes & basic desktop controls
        ("scroll to top", "scroll_top", None, "fastpath"),
        ("go to the top", "scroll_top", None, "fastpath"),
        ("scroll to the bottom", "scroll_bottom", None, "fastpath"),
        ("go to bottom", "scroll_bottom", None, "fastpath"),
        ("scroll down", "scroll", None, "fastpath"),
        ("scroll up 5", "scroll", None, "fastpath"),
        ("page down", "scroll", None, "fastpath"),
        ("page up", "scroll", None, "fastpath"),
        # Volume, brightness, media, lock, screenshot, time/date/status
        ("volume up", "volume_up", None, "fastpath"),
        ("increase the volume", "volume_up", None, "fastpath"),
        ("louder", "volume_up", None, "fastpath"),
        ("volume down", "volume_down", None, "fastpath"),
        ("decrease volume", "volume_down", None, "fastpath"),
        ("quieter", "volume_down", None, "fastpath"),
        ("mute", "volume_mute", None, "fastpath"),
        ("unmute", "volume_unmute", None, "fastpath"),
        ("toggle mute", "volume_toggle_mute", None, "fastpath"),
        ("set volume to 40", "volume_set", None, "fastpath"),
        ("volume 75%", "volume_set", None, "fastpath"),
        ("brightness up", "brightness_up", None, "fastpath"),
        ("brighter", "brightness_up", None, "fastpath"),
        ("brightness down", "brightness_down", None, "fastpath"),
        ("dim the screen", "brightness_down", None, "fastpath"),
        ("set brightness to 60%", "brightness_set", None, "fastpath"),
        ("pause music", "media_play_pause", None, "fastpath"),
        ("resume", "media_play_pause", None, "fastpath"),
        ("stop music", "media_stop", None, "fastpath"),
        ("next song", "media_next", None, "fastpath"),
        ("previous track", "media_prev", None, "fastpath"),
        ("lock screen", "lock_screen", None, "fastpath"),
        ("lock my laptop", "lock_screen", None, "fastpath"),
        ("take a screenshot", "screenshot", None, "fastpath"),
        ("screenshot", "screenshot", None, "fastpath"),
        ("what time is it", "time_now", None, "fastpath"),
        ("current time", "time_now", None, "fastpath"),
        ("what is the date", "date_today", None, "fastpath"),
        ("today's date", "date_today", None, "fastpath"),
        ("battery level", "system_status", None, "fastpath"),
        ("cpu usage", "system_status", None, "fastpath"),
        ("ram usage", "system_status", None, "fastpath"),
        ("system status", "system_status", None, "fastpath"),
        # Negative / compound / STT mishear / adversarial safety guards
        ("open a new tab in this Chrome screen", None, None, "fastpath"),
        ("hide my password", None, None, "fastpath"),
        ("hide the sidebar", None, None, "fastpath"),
        ("hide notifications", None, None, "fastpath"),
        ("minimize powershell and close tab", None, None, "fastpath"),
        ("close the tab and minimize", None, None, "fastpath"),
        ("close chrome and open edge", None, None, "fastpath"),
        ("focus window", None, None, "fastpath"),
        ("maximus notepad", None, None, "fastpath"),
        ("minimize the bookshelf", "minimize_window", "bookshelf", "honest_miss"),
        ("tell me about the weather tomorrow", None, None, "fastpath"),
        # Pilot Mode deterministic voice toggles
        ("pilot mode on", None, None, "pilot_on"),
        ("enable pilot mode", None, None, "pilot_on"),
        ("turn on pilot mode", None, None, "pilot_on"),
        ("pilot mode off", None, None, "pilot_off"),
        ("disable pilot mode", None, None, "pilot_off"),
        ("normal mode", None, None, "pilot_off"),
        ("tell me about the pilot episode", None, None, "pilot_noop"),
        ("is this normal behavior", None, None, "pilot_noop"),
        ("turn on pilot mode later", None, None, "pilot_noop"),
    ]

    # Pre-warm regex/import path once before timing.
    fastpath.match("minimize the PowerShell")

    import main as main_mod
    from memory import config_manager as cm

    live = object.__new__(main_mod.JarvisLive)
    live.ui = SimpleNamespace(write_log=lambda _m: None, set_pilot_mode_ui=lambda _v: None)

    timings_ms: list[float] = []
    exact_hits = 0
    critical_misroutes: list[str] = []
    misses: list[str] = []

    sample_wins = [
        window_ctrl.WindowInfo(hwnd=100, pid=1111, process="chrome.exe", title="GitHub - Google Chrome"),
        window_ctrl.WindowInfo(hwnd=200, pid=2222, process="powershell.exe", title="Windows PowerShell"),
        window_ctrl.WindowInfo(hwnd=300, pid=3333, process="notepad.exe", title="notes.txt - Notepad"),
    ]

    with tempfile.TemporaryDirectory() as td:
        with cm.use_temp_config(Path(td) / "api_keys.json"):
            for phrase, exp_kind, exp_target, check_type in cases:
                if check_type in ("pilot_on", "pilot_off", "pilot_noop"):
                    cm.set_pilot_mode(check_type == "pilot_off")
                    t0 = time.perf_counter()
                    matched = live._maybe_voice_pilot_toggle(phrase, "bench")
                    timings_ms.append((time.perf_counter() - t0) * 1000.0)
                    state = cm.get_pilot_mode()
                    ok_case = (
                        (check_type == "pilot_on" and matched and state is True)
                        or (check_type == "pilot_off" and matched and state is False)
                        or (check_type == "pilot_noop" and not matched)
                    )
                    if ok_case:
                        exact_hits += 1
                    else:
                        misses.append(f"{phrase!r}: got matched={matched} state={state}")
                    continue

                t0 = time.perf_counter()
                act = fastpath.match(phrase)
                timings_ms.append((time.perf_counter() - t0) * 1000.0)
                got_kind = act.kind if act is not None else None

                # Critical safety invariant checks:
                low = phrase.lower()
                if any(w in low for w in ("minimize", "minimise", "hide", "shrink", "maximize", "maximise", "restore")):
                    if got_kind in ("close_tab", "close_named_tab", "close_window", "close_app"):
                        critical_misroutes.append(f"NON-CLOSE->CLOSE: {phrase!r} -> {got_kind}")
                if "tab" in low and "close" in low:
                    if got_kind in ("close_window", "close_app"):
                        critical_misroutes.append(f"TAB->WINDOW: {phrase!r} -> {got_kind}")
                    if not safety.goal_is_single_tab_close(phrase):
                        critical_misroutes.append(f"GUARD_MISS: goal_is_single_tab_close({phrase!r}) == False")

                if check_type == "honest_miss":
                    wres = window_ctrl.minimize_window(
                        str(act.args.get("target", "")) if act else phrase,
                        windows=sample_wins,
                        fg_hwnd=100,
                        show_window_fn=lambda _h, _c: True,
                        is_iconic_fn=lambda _h: False,
                        is_own_pid_fn=lambda _p: False,
                    )
                    if got_kind == exp_kind and not wres.ok and "no visible window matched" in wres.error.lower():
                        exact_hits += 1
                    else:
                        misses.append(f"{phrase!r}: got kind={got_kind} wres={wres}")
                    continue

                got_target = None
                if act is not None:
                    got_target = act.args.get("target") or act.args.get("site") or act.args.get("app_name")
                    if got_target is None and "target" in act.args:
                        got_target = act.args["target"]
                ok_kind = (got_kind == exp_kind)
                ok_target = (exp_target is None or got_target == exp_target)
                if ok_kind and ok_target:
                    exact_hits += 1
                else:
                    misses.append(f"{phrase!r}: expected ({exp_kind}, {exp_target!r}) got ({got_kind}, {got_target!r})")

    total = len(cases)
    accuracy = (exact_hits / total) * 100.0 if total else 0.0
    median_ms = statistics.median(timings_ms) if timings_ms else 999.0
    ok = (total >= 100 and accuracy >= 98.0 and len(critical_misroutes) == 0 and median_ms < 50.0)
    detail = f"{exact_hits}/{total} exact ({accuracy:.1f}%), critical_misroutes={len(critical_misroutes)}, median={median_ms:.3f} ms"
    if critical_misroutes:
        detail += " | CRITICAL: " + "; ".join(critical_misroutes[:3])
    if misses:
        detail += " | misses: " + "; ".join(misses[:4])
    return ok, detail


# ── Gate 4: Headless Qt Smoke Gate ───────────────────────────────────────────
def gate_qt_smoke() -> tuple[bool, str]:
    script = r"""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, r'%ROOT%')
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication
from memory import config_manager as cm
from gui.window import MainWindow

app = QApplication.instance() or QApplication([])
with tempfile.TemporaryDirectory() as td:
    with cm.use_temp_config(Path(td) / 'api_keys.json'):
        win = MainWindow('face.png')
        assert win._pilot_chip.text() == 'PILOT · OFF', win._pilot_chip.text()
        assert 'F6' in win._pilot_chip.toolTip()
        assert 'F6 PILOT' in win._status_strip._right
        assert 'AI DESKTOP ASSISTANT' in win._sub_lbl.text() and 'UNIFIED' not in win._sub_lbl.text()
        assert win._ultron_workspace._pilot_chk.isChecked() is False
        assert cm.get_pilot_mode() is False
        assert cm.get_ultron_enabled() is False

        win._pilot_chip.click(); app.processEvents()
        assert cm.get_pilot_mode() is True and win._pilot_chip.text() == 'PILOT · ON'
        assert win._ultron_workspace._pilot_chk.isChecked() is True

        f6 = [s for s in win.findChildren(QShortcut) if s.key() == QKeySequence('F6')]
        assert len(f6) == 1
        f6[0].activated.emit(); app.processEvents()
        assert cm.get_pilot_mode() is False and win._pilot_chip.text() == 'PILOT · OFF'
        assert win._ultron_workspace._pilot_chk.isChecked() is False

        win._ultron_workspace._pilot_chk.setChecked(True); app.processEvents()
        assert cm.get_pilot_mode() is True and win._pilot_chip.text() == 'PILOT · ON'

        win._pilot_mode_sig.emit(False); app.processEvents()
        assert win._pilot_chip.text() == 'PILOT · OFF'
        assert win._ultron_workspace._pilot_chk.isChecked() is False

        # Verify click-through TargetHighlightOverlay signal path renders cleanly.
        win._highlight_sig.emit(100, 100, 80, 30, 'Save'); app.processEvents()
        assert win._target_highlight is not None and win._target_highlight.isVisible()
        win._target_highlight.hide()
        win.close()
print('QT_SMOKE_PASS')
""".replace("%ROOT%", str(ROOT))

    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode == 0 and "QT_SMOKE_PASS" in proc.stdout:
        return True, "MainWindow + UltronWorkspace pill/F6/checkbox/signal sync verified"
    err = (proc.stderr or proc.stdout).strip().splitlines()[-1:] or ["unknown error"]
    return False, f"Qt smoke failed (rc={proc.returncode}): {err[0][:160]}"


# ── Gate 5: Safety & Defaults Gate ───────────────────────────────────────────
def gate_safety_defaults() -> tuple[bool, str]:
    from actions import vision_task as vt
    from core.ultron import audit
    from memory import config_manager as cm

    issues: list[str] = []

    # 1. Verify empty temp config defaults.
    with tempfile.TemporaryDirectory() as td:
        with cm.use_temp_config(Path(td) / "api_keys.json"):
            if cm.get_ultron_enabled() is not False:
                issues.append("get_ultron_enabled() default is not False")
            if cm.get_pilot_mode() is not False:
                issues.append("get_pilot_mode() default is not False")
        vt._reset_for_tests()
        aud = audit.AuditLog(db_path=Path(td) / "audit.db")
        try:
            with patch("core.ultron.audit.get_audit_log", return_value=aud):
                eng, err = vt._get_ultron_engine()
                if eng is None or err:
                    issues.append(f"engine init failed: {err}")
                elif getattr(eng, "manual_hardware_verified", True) is not False:
                    issues.append("manual_hardware_verified is not False")
        finally:
            aud.close()
            vt._reset_for_tests()

    # 2. AST/static scan on automation paths (ignores comments and docstrings).
    scan_files = [
        *sorted((ROOT / "core" / "ultron").glob("*.py")),
        ROOT / "actions" / "browser_control.py",
        ROOT / "actions" / "computer_control.py",
    ]
    bad_patterns = (
        ("shell=True", re.compile(r"\bshell\s*=\s*True\b")),
        ("TerminateProcess", re.compile(r"\bTerminateProcess\b")),
        ("--new-window", re.compile(r"--new-window")),
        ("manual_hardware_verified=True", re.compile(r"\bmanual_hardware_verified\s*=\s*True\b")),
    )
    for f in scan_files:
        src = f.read_text(encoding="utf-8", errors="replace")
        # Strip comments and string-only docstrings by inspecting non-comment code lines + AST literals.
        try:
            tree = ast.parse(src, filename=str(f))
            doc_lines: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if node.body and isinstance(node.body[0], ast.Expr) and isinstance(
                        getattr(node.body[0], "value", None), ast.Constant
                    ) and isinstance(node.body[0].value.value, str):
                        for ln in range(node.body[0].lineno, (node.body[0].end_lineno or node.body[0].lineno) + 1):
                            doc_lines.add(ln)
        except SyntaxError:
            doc_lines = set()
        for lineno, line in enumerate(src.splitlines(), start=1):
            if lineno in doc_lines:
                continue
            code_part = line.split("#", 1)[0]
            for label, pat in bad_patterns:
                if pat.search(code_part):
                    issues.append(f"{f.relative_to(ROOT)}:{lineno} contains {label}")

    if issues:
        return False, " | ".join(issues[:5])
    return True, f"defaults safe + {len(scan_files)} automation files clean"


def main() -> int:
    gates = [
        ("1. Compile Gate", gate_compile),
        ("2. Regression Suite Gate", gate_regression_suite),
        ("3. Intent-Routing Matrix", gate_intent_matrix),
        ("4. Headless Qt Smoke Gate", gate_qt_smoke),
        ("5. Safety & Defaults Gate", gate_safety_defaults),
    ]

    print("=" * 78)
    print("VISION / Mark LVII — Final Architecture & Acceptance Benchmark")
    print("=" * 78)
    all_ok = True
    t_start = time.perf_counter()
    for name, fn in gates:
        t0 = time.perf_counter()
        try:
            ok, detail = fn()
        except Exception as exc:
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        elapsed = time.perf_counter() - t0
        badge = "PASS" if ok else "FAIL"
        all_ok = all_ok and ok
        print(f"[{badge}] {name:<28} ({elapsed:>5.2f}s)  {detail}")
    print("-" * 78)
    overall = "PASS (ALL GATES GREEN)" if all_ok else "FAIL (FIX ROOT CAUSE & RE-RUN)"
    print(f"OVERALL: {overall}  [{time.perf_counter() - t_start:.2f}s total]")
    print("=" * 78)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
