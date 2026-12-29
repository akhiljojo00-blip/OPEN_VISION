"""Regression tests for deterministic window control & caption-button safety.

Strictly uses temp config and temp AuditLog (never touches config/api_keys.json
or memory/ultron_audit.db).
"""
from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from core import confirm, screenact, screenview
from core.ultron import (
    audit,
    dsl,
    fastpath,
    loop as lmod,
    perception,
    router as rmod,
    safety,
    stop as stop_mod,
    vision_fallback as vf,
    window_ctrl as wc,
)


def _win(hwnd: int, pid: int, process: str, title: str, *, iconic: bool = False, zoomed: bool = False):
    return wc.WindowInfo(hwnd=hwnd, pid=pid, process=process, title=title, is_iconic=iconic, is_zoomed=zoomed)


class TestFastpathWindowPrecision(unittest.TestCase):
    def test_minimize_variants_route_to_minimize_window(self) -> None:
        cases = [
            ("minimize the PowerShell", "powershell"),
            ("minimize powershell window", "powershell"),
            ("minimize this window", ""),
            ("minimize active window", ""),
            ("minimize it", ""),
            ("minimize", ""),
            ("hide chrome", "chrome"),
            ("shrink notepad", "notepad"),
            ("send powershell to taskbar", "powershell"),
            ("Please minimize the PowerShell window.", "powershell"),
        ]
        for phrase, expected_target in cases:
            with self.subTest(phrase=phrase):
                act = fastpath.match(phrase)
                self.assertIsNotNone(act, f"expected match for {phrase!r}")
                self.assertEqual(act.kind, "minimize_window")
                self.assertEqual(act.args.get("target"), expected_target)
                self.assertFalse(act.requires_confirm)

    def test_maximize_restore_focus_variants(self) -> None:
        self.assertEqual(fastpath.match("maximize notepad").kind, "maximize_window")
        self.assertEqual(fastpath.match("maximize notepad").args["target"], "notepad")
        self.assertEqual(fastpath.match("restore powershell").kind, "restore_window")
        self.assertEqual(fastpath.match("unminimize the chrome window").args["target"], "chrome")
        f = fastpath.match("switch to powershell")
        self.assertIsNotNone(f)
        self.assertEqual(f.kind, "focus_window")
        self.assertEqual(f.args["target"], "powershell")
        # Fixed tab intent takes priority over generic open_app.
        self.assertEqual(fastpath.match("open new tab").kind, "new_tab")

    def test_negative_guards_block_ambiguous_and_non_window_phrases(self) -> None:
        for phrase in (
            "hide my password",
            "hide the sidebar",
            "hide notifications",
            "minimize powershell and close tab",
            "close the tab and minimize",
            "focus window",
        ):
            with self.subTest(phrase=phrase):
                act = fastpath.match(phrase)
                if act is not None:
                    self.assertNotIn(act.kind, ("close_tab", "close_window", "minimize_window"))


class TestWindowCtrlDeterministic(unittest.TestCase):
    def _sample_wins(self):
        return [
            _win(100, 1111, "chrome.exe", "GitHub - Google Chrome"),
            _win(200, 2222, "powershell.exe", "Windows PowerShell"),
            _win(300, 3333, "notepad.exe", "notes.txt - Notepad"),
            _win(900, 9999, "python.exe", "VISION"),
        ]

    def test_minimize_calls_showwindow_and_verifies_isiconic(self) -> None:
        wins = self._sample_wins()
        calls: list[tuple[int, int]] = []
        state = {"iconic": False}

        def _show(hwnd: int, cmd: int) -> bool:
            calls.append((hwnd, cmd))
            if cmd == wc.SW_MINIMIZE:
                state["iconic"] = True
            return True

        res = wc.minimize_window(
            "the PowerShell",
            windows=wins,
            fg_hwnd=100,
            show_window_fn=_show,
            is_iconic_fn=lambda h: state["iconic"] if h == 200 else False,
            is_own_pid_fn=lambda p: p == 9999,
        )
        self.assertTrue(res.ok)
        self.assertTrue(res.verified)
        self.assertEqual(calls, [(200, wc.SW_MINIMIZE)])
        self.assertEqual(res.hwnd, 200)

    def test_maximize_and_restore_verify_state(self) -> None:
        wins = self._sample_wins()
        state = {"zoomed": False, "iconic": True}

        def _show(hwnd: int, cmd: int) -> bool:
            if cmd == wc.SW_MAXIMIZE:
                state["zoomed"] = True
            elif cmd == wc.SW_RESTORE:
                state["iconic"] = False
            return True

        rm = wc.maximize_window(
            "notepad",
            windows=wins,
            fg_hwnd=100,
            show_window_fn=_show,
            is_zoomed_fn=lambda h: state["zoomed"] if h == 300 else False,
            is_own_pid_fn=lambda p: p == 9999,
        )
        self.assertTrue(rm.ok)
        self.assertTrue(rm.verified)
        self.assertEqual(rm.hwnd, 300)

        rr = wc.restore_window(
            "powershell",
            windows=wins,
            fg_hwnd=100,
            show_window_fn=_show,
            is_iconic_fn=lambda h: state["iconic"] if h == 200 else False,
            is_own_pid_fn=lambda p: p == 9999,
        )
        self.assertTrue(rr.ok)
        self.assertTrue(rr.verified)
        self.assertEqual(rr.hwnd, 200)

    def test_missing_or_ambiguous_target_never_hits_random_window(self) -> None:
        wins = self._sample_wins()
        calls: list[tuple[int, int]] = []
        res = wc.minimize_window(
            "nonexistent_app_xyz",
            windows=wins,
            fg_hwnd=100,
            show_window_fn=lambda h, c: calls.append((h, c)) or True,
            is_iconic_fn=lambda _h: False,
            is_own_pid_fn=lambda p: p == 9999,
        )
        self.assertFalse(res.ok)
        self.assertEqual(calls, [])

        # Weak ambiguous substring match across two distinct processes.
        amb = [
            _win(10, 101, "alpha_tool.exe", "Dashboard"),
            _win(20, 202, "beta_tool.exe", "Monitor"),
        ]
        ra = wc.minimize_window(
            "tool",
            windows=amb,
            fg_hwnd=999,
            show_window_fn=lambda h, c: calls.append((h, c)) or True,
            is_iconic_fn=lambda _h: False,
            is_own_pid_fn=lambda _p: False,
        )
        self.assertFalse(ra.ok)
        self.assertIn("ambiguous", ra.error.lower())
        self.assertEqual(calls, [])

    def test_self_window_protection_and_close_confirmation(self) -> None:
        wins = self._sample_wins()
        calls: list[tuple[int, int]] = []
        r_self = wc.minimize_window(
            "this window",
            windows=wins,
            fg_hwnd=900,
            show_window_fn=lambda h, c: calls.append((h, c)) or True,
            is_iconic_fn=lambda _h: False,
            is_own_pid_fn=lambda p: p == 9999,
        )
        self.assertFalse(r_self.ok)
        self.assertIn("vision", r_self.error.lower())
        self.assertEqual(calls, [])

        posted: list[int] = []
        r_unconf = wc.close_window(
            "powershell",
            confirmed=False,
            windows=wins,
            fg_hwnd=100,
            post_close_fn=lambda h: posted.append(h) or True,
            is_own_pid_fn=lambda p: p == 9999,
        )
        self.assertFalse(r_unconf.ok)
        self.assertEqual(posted, [])

        r_conf = wc.close_window(
            "powershell",
            confirmed=True,
            windows=wins,
            fg_hwnd=100,
            post_close_fn=lambda h: posted.append(h) or True,
            is_own_pid_fn=lambda p: p == 9999,
        )
        self.assertTrue(r_conf.ok)
        self.assertEqual(posted, [200])


class TestSafetyAndLoopCloseGuards(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self._aud = audit.AuditLog(db_path=Path(self._td.name) / "audit.db")
        self._stop = stop_mod.StopController(
            key_down_fn=lambda _vk: False,
            cursor_pos_fn=lambda: None,
            release_fn=lambda: [],
            audit_log=self._aud,
        )
        screenact.set_halt_fn(None)

    def tearDown(self) -> None:
        self._stop.stop_watching()
        self._stop.detach()
        screenact.set_halt_fn(None)
        confirm.clear_all()
        confirm.bind(None, None, None)
        self._aud.close()
        self._td.cleanup()

    def _snap_with_captions(self):
        els = [
            screenview.Element(
                eid=29, role="button", name="Minimize", value="",
                left=680, top=0, width=40, height=30, enabled=True, automation_id="MinimizeButton",
            ),
            screenview.Element(
                eid=30, role="button", name="Maximize", value="",
                left=720, top=0, width=40, height=30, enabled=True, automation_id="MaximizeButton",
            ),
            screenview.Element(
                eid=31, role="button", name="Close", value="",
                left=760, top=0, width=40, height=30, enabled=True, automation_id="CloseButton",
            ),
        ]
        view = screenview.View(
            app="powershell.exe", title="Windows PowerShell", pid=2222,
            bounds=(0, 0, 800, 600), elements=els, source="uia", degraded=False,
        )
        return perception.Snapshot(
            at_ms=time.monotonic() * 1000.0, hwnd=200, pid=2222,
            app="powershell.exe", title="Windows PowerShell", view=view,
            image=Image.new("RGB", (800, 600), (20, 20, 30)),
            monitor={"left": 0, "top": 0, "width": 800, "height": 600},
            px_per_unit=1.0, thumb=np.zeros((40, 64), dtype=np.uint8),
        )

    def test_safety_classifies_close_buttons_as_standard(self) -> None:
        v_close = safety.classify_action("click", target_name="Close", target_role="button")
        self.assertEqual(v_close.level, safety.LEVEL_STANDARD)
        v_tab = safety.classify_action("click", target_name="Close Tab", target_role="button")
        self.assertEqual(v_tab.level, safety.LEVEL_STANDARD)
        v_win = safety.classify_action("close_window")
        self.assertEqual(v_win.level, safety.LEVEL_STANDARD)
        v_min = safety.classify_action("click", target_name="Minimize", target_role="button")
        self.assertEqual(v_min.level, safety.LEVEL_ALLOW)
        self.assertFalse(safety.goal_allows_close("minimize the PowerShell"))
        self.assertTrue(safety.goal_allows_close("close the PowerShell"))

    def test_mocked_llm_close_button_and_shortcuts_blocked_on_minimize_goal(self) -> None:
        snap = self._snap_with_captions()

        class _Snapper:
            def take(self, **_kw):
                return snap

            def read_now(self, **_kw):
                return snap

        for bad_dsl in ('click #31 "Close"\n', "press alt+f4\n", "press ctrl+w\n"):
            with self.subTest(bad_dsl=bad_dsl.strip()):
                rtr = rmod.ModelRouter(stream_fn=lambda _m, _s, _p, _ev, d=bad_dsl: iter([d]))
                eng = lmod.ExecutionEngine(
                    router=rtr, snapshotter=_Snapper(),
                    stop_ctrl=self._stop, audit_log=self._aud,
                    manual_hardware_verified=False,
                )
                with patch.object(screenact, "click") as mock_click, \
                     patch.object(screenact, "press") as mock_press:
                    res = eng.run("minimize the PowerShell", allow_fastpath=False, max_rounds=1)
                mock_click.assert_not_called()
                mock_press.assert_not_called()
                self.assertEqual(res.status, lmod.STATUS_BLOCKED)

    def test_find_element_refuses_mismatched_id_close_for_minimize(self) -> None:
        snap = self._snap_with_captions()
        eng = lmod.ExecutionEngine(
            router=rmod.ModelRouter(stream_fn=lambda _m, _s, _p, _ev: iter([])),
            stop_ctrl=self._stop, audit_log=self._aud,
        )
        # LLM erroneously sends #31 (Close) while asking for "Minimize".
        el = eng._find_element(snap, 31, "Minimize", role="button")
        self.assertIsNotNone(el)
        self.assertEqual(el.eid, 29)
        self.assertEqual(el.name, "Minimize")

    def test_point_blocks_mismatched_close_mark_and_audits_valid_mark(self) -> None:
        snap = self._snap_with_captions()
        mm = vf.build_mark_map(
            snap.image,
            [
                {"label": "Minimize", "left": 680, "top": 0, "width": 40, "height": 30},
                {"label": "Maximize", "left": 720, "top": 0, "width": 40, "height": 30},
                {"label": "Close", "left": 760, "top": 0, "width": 40, "height": 30},
            ],
            hwnd=200, title="Windows PowerShell", monitor=snap.monitor, thumb=snap.thumb,
        )
        self.assertIsNotNone(mm.annotated_image)
        self.assertEqual(len(mm.marks), 3)

        eng = lmod.ExecutionEngine(
            router=rmod.ModelRouter(stream_fn=lambda _m, _s, _p, _ev: iter(["3"])),
            stop_ctrl=self._stop, audit_log=self._aud,
        )
        with eng._lock:
            eng._active_goal = "minimize the PowerShell"

        # Mismatched mark #3 (Close) must be blocked!
        bad_cmd = dsl.Command(verb="point", args={"target": "minimize button"}, raw='point "minimize button"')
        with patch.object(screenact, "click") as mock_click:
            rec, _reobs, _aw = eng._dispatch_allowed(bad_cmd, snap, None, mm, epoch=0, run_cancel=threading.Event())
        mock_click.assert_not_called()
        self.assertEqual(rec.status, lmod.STATUS_BLOCKED)

        # Valid mark #1 (Minimize) records mark_id, label, x, y in temp audit log.
        ok_cmd = dsl.Command(verb="point", args={"target": "Minimize"}, raw='point "Minimize"')
        with patch.object(screenact, "click", return_value=screenact.Act(ok=True, action="click")) as mock_click:
            rec2, _r2, _a2 = eng._dispatch_allowed(ok_cmd, snap, None, mm, epoch=0, run_cancel=threading.Event())
        mock_click.assert_called_once()
        self.assertEqual(rec2.status, lmod.STATUS_CHANGED_UNVERIFIED)
        rows = self._aud.recent(10)
        mark_rows = [r for r in rows if r.get("action_type") == "loop:point_mark"]
        self.assertEqual(len(mark_rows), 1)
        self.assertIn("mark #1", mark_rows[0]["target_summary"])
        self.assertIn("(700,15)", mark_rows[0]["target_summary"])


if __name__ == "__main__":
    unittest.main()
