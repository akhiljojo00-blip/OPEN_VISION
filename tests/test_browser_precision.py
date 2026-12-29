"""Regression tests for browser tab-vs-window isolation & existing-Chrome reuse.

Uses temp config and temp AuditLog (never touches config/api_keys.json or
memory/ultron_audit.db).
"""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from actions import browser_control as bc, computer_control as cc
from core import confirm, screenact, screenview
from core.ultron import (
    audit,
    fastpath,
    loop as lmod,
    perception,
    router as rmod,
    safety,
    stop as stop_mod,
    window_ctrl as wc,
)


def _win(hwnd: int, pid: int, process: str, title: str):
    return wc.WindowInfo(hwnd=hwnd, pid=pid, process=process, title=title)


class TestBrowserFastpathPrecision(unittest.TestCase):
    def test_open_site_and_shortcut_match_open_site(self) -> None:
        for phrase in ("open YouTube", "open the YouTube shortcut", "open gmail", "open github site"):
            with self.subTest(phrase=phrase):
                act = fastpath.match(phrase)
                self.assertIsNotNone(act, f"expected match for {phrase!r}")
                self.assertEqual(act.kind, "open_site")
                self.assertTrue(act.args["url"].startswith("https://"))

    def test_close_named_tab_and_no_row563_open_app_collision(self) -> None:
        act = fastpath.match("close the YouTube tab")
        self.assertIsNotNone(act)
        self.assertEqual(act.kind, "close_named_tab")
        self.assertEqual(act.args["site"], "youtube")
        self.assertTrue(act.requires_confirm)

        act2 = fastpath.match("close the youtube tab in chrome screen")
        self.assertIsNotNone(act2)
        self.assertEqual(act2.kind, "close_named_tab")
        self.assertEqual(act2.args["browser"], "chrome")

        # Row #563 regression: never match "a new tab in this Chrome screen" as open_app.
        self.assertIsNone(fastpath.match("open a new tab in this Chrome screen"))
        # Desktop apps stay open_app (not hijacked by open_site).
        self.assertEqual(fastpath.match("open Spotify").kind, "open_app")
        self.assertEqual(fastpath.match("open WhatsApp").kind, "open_app")


class TestTabVsWindowIsolation(unittest.TestCase):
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
        safety.set_active_user_goal("")

    def tearDown(self) -> None:
        safety.set_active_user_goal("")
        self._stop.stop_watching()
        self._stop.detach()
        screenact.set_halt_fn(None)
        confirm.clear_all()
        confirm.bind(None, None, None)
        self._aud.close()
        self._td.cleanup()

    def _chrome_snap(self):
        els = [
            screenview.Element(
                eid=31, role="button", name="Close", value="",
                left=760, top=0, width=40, height=30, enabled=True, automation_id="CloseButton",
            ),
            screenview.Element(
                eid=44, role="button", name="Close Tab", value="",
                left=220, top=8, width=18, height=18, enabled=True, automation_id="TabCloseButton",
            ),
        ]
        view = screenview.View(
            app="chrome.exe", title="YouTube - Google Chrome", pid=4444,
            bounds=(0, 0, 800, 600), elements=els, source="uia", degraded=False,
        )
        return perception.Snapshot(
            at_ms=time.monotonic() * 1000.0, hwnd=400, pid=4444,
            app="chrome.exe", title="YouTube - Google Chrome", view=view,
            image=Image.new("RGB", (800, 600), (255, 255, 255)),
            monitor={"left": 0, "top": 0, "width": 800, "height": 600},
            px_per_unit=1.0, thumb=np.zeros((40, 64), dtype=np.uint8),
        )

    def test_single_tab_close_blocks_window_close_shortcuts_and_x_button(self) -> None:
        snap = self._chrome_snap()

        class _Snapper:
            def take(self, **_kw):
                return snap

            def read_now(self, **_kw):
                return snap

        for bad_dsl in (
            'click #31 "Close"\n',
            "press alt+f4\n",
            "press ctrl+shift+w\n",
            "press ctrl+q\n",
        ):
            with self.subTest(bad_dsl=bad_dsl.strip()):
                rtr = rmod.ModelRouter(stream_fn=lambda _m, _s, _p, _ev, d=bad_dsl: iter([d]))
                eng = lmod.ExecutionEngine(
                    router=rtr, snapshotter=_Snapper(),
                    stop_ctrl=self._stop, audit_log=self._aud,
                    manual_hardware_verified=False,
                )
                with patch.object(screenact, "click") as mock_click, \
                     patch.object(screenact, "press") as mock_press:
                    res = eng.run("close the youtube tab", allow_fastpath=False, max_rounds=1)
                mock_click.assert_not_called()
                mock_press.assert_not_called()
                self.assertEqual(res.status, lmod.STATUS_BLOCKED)

    def test_computer_control_close_app_blocked_during_single_tab_close(self) -> None:
        safety.set_active_user_goal("close the youtube tab")
        res = cc._close_app("Chrome")
        self.assertIn("status=failed", res)
        self.assertIn("single tab", res)

    def test_close_matching_tab_noops_when_no_tab_matches(self) -> None:
        wins = [_win(400, 4444, "chrome.exe", "GitHub - Google Chrome")]
        pressed: list[str] = []
        res = wc.close_matching_tab(
            "youtube",
            windows=wins,
            find_tabs_fn=lambda _h: [{"name": "GitHub", "left": 10, "top": 8, "width": 120, "height": 28}],
            focus_fn=lambda _h: True,
            click_tab_fn=lambda _t: True,
            title_fn=lambda _h: "GitHub - Google Chrome",
            press_fn=lambda: pressed.append("ctrl+w") or True,
        )
        self.assertFalse(res.ok)
        self.assertEqual(pressed, [])
        self.assertIn("no tab matching 'youtube' found", res.error.lower())

    def test_close_matching_tab_switches_verifies_title_then_ctrl_w(self) -> None:
        wins = [_win(400, 4444, "chrome.exe", "GitHub - Google Chrome")]
        state = {"title": "GitHub - Google Chrome"}
        events: list[str] = []

        def _click_tab(tab):
            events.append(f"click_tab:{tab['name']}")
            state["title"] = "YouTube - Google Chrome"
            return True

        res = wc.close_matching_tab(
            "youtube",
            windows=wins,
            find_tabs_fn=lambda _h: [
                {"name": "GitHub", "left": 10, "top": 8, "width": 120, "height": 28},
                {"name": "YouTube", "left": 140, "top": 8, "width": 120, "height": 28},
            ],
            focus_fn=lambda h: events.append(f"focus:{h}") or True,
            click_tab_fn=_click_tab,
            title_fn=lambda _h: state["title"],
            press_fn=lambda: events.append("ctrl+w") or True,
        )
        self.assertTrue(res.ok)
        self.assertTrue(res.verified)
        self.assertEqual(events, ["focus:400", "click_tab:YouTube", "ctrl+w"])


class TestExistingChromeReuse(unittest.TestCase):
    def test_open_url_reuses_existing_chrome_tab_if_open(self) -> None:
        wins = [_win(400, 4444, "chrome.exe", "GitHub - Google Chrome")]
        launched: list[tuple[str, str]] = []
        clicked: list[str] = []
        res = wc.open_url_in_chrome(
            "https://www.youtube.com/",
            site_hint="youtube",
            windows=wins,
            find_tabs_fn=lambda _h: [{"name": "(2) YouTube", "left": 140, "top": 8, "width": 120, "height": 28}],
            focus_fn=lambda _h: True,
            click_tab_fn=lambda t: clicked.append(t["name"]) or True,
            find_chrome_fn=lambda: r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            launch_fn=lambda exe, url: launched.append((exe, url)) or True,
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.action, "switch_tab")
        self.assertEqual(clicked, ["(2) YouTube"])
        self.assertEqual(launched, [])

    def test_open_url_invokes_chrome_exe_directly_never_edge_or_new_window(self) -> None:
        wins = [_win(400, 4444, "chrome.exe", "New Tab - Google Chrome")]
        launched: list[tuple[str, str]] = []
        res = wc.open_url_in_chrome(
            "https://www.youtube.com/",
            site_hint="youtube",
            windows=wins,
            find_tabs_fn=lambda _h: [{"name": "New Tab", "left": 10, "top": 8, "width": 120, "height": 28}],
            focus_fn=lambda _h: True,
            click_tab_fn=lambda _t: True,
            find_chrome_fn=lambda: r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            launch_fn=lambda exe, url: launched.append((exe, url)) or True,
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.action, "open_in_chrome")
        self.assertEqual(len(launched), 1)
        self.assertIn("chrome.exe", launched[0][0].lower())
        self.assertNotIn("edge", launched[0][0].lower())
        self.assertEqual(launched[0][1], "https://www.youtube.com/")

    def test_browser_control_open_native_prefers_running_chrome_over_os_startfile(self) -> None:
        with patch.object(wc, "is_chrome_running", return_value=True), \
             patch.object(wc, "open_url_in_chrome", return_value=wc.WindowResult(True, False, "open_in_chrome", detail="opened in chrome")) as mock_open, \
             patch("os.startfile") as mock_startfile, \
             patch("webbrowser.open") as mock_wb:
            out = bc._open_native("https://www.youtube.com/", None)
        mock_open.assert_called_once()
        mock_startfile.assert_not_called()
        mock_wb.assert_not_called()
        self.assertIn("chrome", out.lower())


if __name__ == "__main__":
    unittest.main()
