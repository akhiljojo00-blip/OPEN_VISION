"""Focused tests for Full Capability Gap Closure (Batches A–D).

Uses isolated temp config and temp AuditLog (never touches config/api_keys.json
or memory/ultron_audit.db).
"""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from core import screenact, screenview
from core.ultron import audit, fastpath, perception, router as rmod
from memory import config_manager as cm
from providers import stt_local_stream
from providers.engine_pipeline import PipelineEngine


class TestTier1ExpandedCommands(unittest.TestCase):
    def test_window_snap_show_desktop_and_scroll_extremes(self) -> None:
        self.assertEqual(fastpath.match("show desktop").kind, "show_desktop")
        self.assertEqual(fastpath.match("minimize all windows").kind, "show_desktop")
        self.assertEqual(fastpath.match("snap window left").kind, "snap_left")
        self.assertEqual(fastpath.match("tile right").kind, "snap_right")
        self.assertEqual(fastpath.match("scroll to top").kind, "scroll_top")
        self.assertEqual(fastpath.match("scroll to the bottom").kind, "scroll_bottom")

    def test_open_url_brightness_media_lock_status_and_time(self) -> None:
        u = fastpath.match("go to github.com")
        self.assertIsNotNone(u)
        self.assertEqual(u.kind, "open_url")
        self.assertEqual(u.args["url"], "https://github.com")
        # Bare "open <domain>" stays rejected per existing test_ultron_fastpath contract.
        self.assertIsNone(fastpath.match("open github.com"))

        self.assertEqual(fastpath.match("brightness up").kind, "brightness_up")
        self.assertEqual(fastpath.match("dim screen").kind, "brightness_down")
        bs = fastpath.match("set brightness to 65%")
        self.assertEqual(bs.kind, "brightness_set")
        self.assertEqual(bs.args["level"], 65)

        self.assertEqual(fastpath.match("stop music").kind, "media_stop")
        self.assertEqual(fastpath.match("toggle mute").kind, "volume_toggle_mute")
        self.assertEqual(fastpath.match("lock screen").kind, "lock_screen")
        self.assertEqual(fastpath.match("take a screenshot").kind, "screenshot")
        self.assertEqual(fastpath.match("what time is it").kind, "time_now")
        self.assertEqual(fastpath.match("today's date").kind, "date_today")
        self.assertEqual(fastpath.match("battery level").kind, "system_status")
        self.assertEqual(fastpath.match("cpu usage").kind, "system_status")

    def test_time_date_and_system_status_execute_locally(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            aud = audit.AuditLog(db_path=Path(td) / "audit.db")
            try:
                r1 = fastpath.try_dispatch("what time is it", audit_log=aud)
                r2 = fastpath.try_dispatch("today's date", audit_log=aud)
                r3 = fastpath.try_dispatch("cpu usage", audit_log=aud)
                self.assertTrue(r1.ok and "time is" in r1.detail)
                self.assertTrue(r2.ok and "today is" in r2.detail)
                self.assertTrue(r3.ok and "CPU" in r3.detail)
            finally:
                aud.close()


class TestPasswordScreenshotPrivacy(unittest.TestCase):
    def test_focused_password_field_blocks_snapshot_image(self) -> None:
        pw_el = screenview.Element(
            eid=1, role="edit", name="Password", value="",
            left=10, top=10, width=200, height=30,
            enabled=True, focused=True, protected=True,
        )
        pw_view = screenview.View(
            app="chrome.exe", title="Login", pid=1234,
            bounds=(0, 0, 800, 600), elements=[pw_el], source="uia", degraded=False,
        )
        self.assertTrue(perception.focused_password_field(pw_view))

        class _FakeUia:
            def look_timed(self, **_kw):
                return pw_view, False, 1.0

            def close(self):
                pass

        snapper = perception.Snapshotter(
            uia_worker=_FakeUia(),
            capture_fn=lambda: (Image.new("RGB", (100, 100), (255, 255, 255)), {"left": 0, "top": 0, "width": 100, "height": 100}, 1.0),
            fg_fn=lambda: (101, 1234, "chrome.exe", "Login"),
        )
        snap = snapper.read_now()
        self.assertTrue(snap.privacy_blocked)
        self.assertIsNone(snap.image)
        self.assertIsNone(snap.thumb)

    def test_fastpath_screenshot_blocked_when_password_focused(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            aud = audit.AuditLog(db_path=Path(td) / "audit.db")
            try:
                with patch("core.ultron.perception.focused_password_field", return_value=True):
                    res = fastpath.try_dispatch("take a screenshot", audit_log=aud)
                self.assertFalse(res.ok)
                self.assertIn("password", res.detail.lower())
            finally:
                aud.close()


class TestCursorSpeedAndHighlight(unittest.TestCase):
    def test_cursor_speed_config_and_effective_move_s(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with cm.use_temp_config(Path(td) / "api_keys.json"):
                self.assertEqual(cm.get_cursor_speed(), "normal")
                cm.set_cursor_speed("instant")
                self.assertEqual(screenact.effective_move_s(), 0.0)
                cm.set_cursor_speed("fast")
                self.assertEqual(screenact.effective_move_s(), 0.08)
                cm.set_cursor_speed("slow")
                self.assertEqual(screenact.effective_move_s(), 0.30)
                with self.assertRaises(ValueError):
                    cm.set_cursor_speed("warp_speed")

    def test_highlight_callback_fires_on_click(self) -> None:
        seen: list[tuple] = []
        screenact.set_highlight_fn(lambda *args: seen.append(args))
        try:
            el = screenview.Element(
                eid=5, role="button", name="OK", value="",
                left=40, top=50, width=80, height=30, enabled=True,
            )
            with patch.object(screenact, "available", return_value=(True, "")), \
                 patch.object(screenact, "_on_screen", return_value=True), \
                 patch.object(screenact, "_lands_on_self", return_value=False), \
                 patch.object(screenact.pyautogui, "moveTo"), \
                 patch.object(screenact.pyautogui, "click"):
                act = screenact.click(el, fast_mode=True)
            self.assertTrue(act.ok)
            self.assertEqual(len(seen), 1)
            self.assertEqual(seen[0][:4], (40, 50, 80, 30))
        finally:
            screenact.set_highlight_fn(None)


class TestLiveToolCallDedupeInPilotMode(unittest.TestCase):
    def test_receive_audio_skips_live_tool_call_when_pilot_mode_on(self) -> None:
        import main as main_mod

        live = object.__new__(main_mod.JarvisLive)
        live.ui = SimpleNamespace(write_log=lambda _m: None, set_state=lambda _s: None)
        live.audio_in_queue = asyncio.Queue()
        live._interrupted = False
        live._turn_done_event = None
        live._resume_handle = None
        live._vision_close_pending = False
        live._vision_busy = False
        live._clear_stall = lambda: None
        live._execute_tool_called = False

        async def _exec(_fc):
            live._execute_tool_called = True
            return SimpleNamespace(id="1", name="open_app", response={})

        live._execute_tool = _exec
        tool_responses = []

        class _Sess:
            async def send_tool_response(self, *, function_responses):
                tool_responses.extend(function_responses)

            async def receive(self):
                yield SimpleNamespace(
                    data=None,
                    server_content=None,
                    session_resumption_update=None,
                    tool_call=SimpleNamespace(function_calls=[SimpleNamespace(id="c1", name="open_app", args={"app_name": "Chrome"})]),
                )

        live.session = _Sess()

        async def _run():
            orig = live.session.receive
            done = False

            async def _once():
                nonlocal done
                if done:
                    raise asyncio.CancelledError()
                done = True
                async for item in orig():
                    yield item

            live.session.receive = _once
            try:
                await live._receive_audio()
            except asyncio.CancelledError:
                pass

        with tempfile.TemporaryDirectory() as td:
            with cm.use_temp_config(Path(td) / "api_keys.json"):
                cm.set_pilot_mode(True)
                asyncio.run(_run())

        self.assertFalse(live._execute_tool_called, "Live tool_call must NOT execute during Pilot Mode")
        self.assertEqual(len(tool_responses), 1)
        self.assertIn("skipped", str(tool_responses[0].response.get("result", "")).lower())
        self.assertTrue(tool_responses[0].response.get("silent"))


class TestOllamaFallbackAndLocalStreamSTT(unittest.TestCase):
    def test_router_falls_back_to_local_ollama_when_cloud_fails(self) -> None:
        rtr = rmod.ModelRouter(
            stream_fn=lambda _m, _s, _p, _ev: (_ for _ in ()).throw(RuntimeError("429 RESOURCE_EXHAUSTED")),
            allow_local_ollama=True,
            ollama_probe_fn=lambda: "llama3.2:latest",
        )
        with patch.object(rtr, "_stream_ollama_local", return_value=iter(["hello", " local"])):
            chunks = list(rtr.stream_text("hi", state_key="ollama-fb-test"))
        self.assertEqual("".join(chunks), "hello local")
        self.assertEqual(rtr.last_metrics.provider, "ollama_local")
        self.assertEqual(rtr.last_metrics.routing_reason, "ollama_local_fallback")
        self.assertTrue(rtr.last_metrics.fallback_used)

    def test_local_stream_stt_reports_honest_unavailable_and_feeds_partials(self) -> None:
        st = stt_local_stream.LocalStreamSTT()
        with patch.object(stt_local_stream, "available_backends", return_value={"vosk": False, "sherpa_onnx": False}):
            ok, msg = st.start()
        self.assertFalse(ok)
        self.assertIn("no local streaming stt installed", msg.lower())

        # Verify PipelineEngine.on_partial receives streamed partials from stream_stt.
        partials: list[str] = []

        class _FakeStream:
            def feed(self, _data: bytes):
                return "open youtube", False

        eng = PipelineEngine(llm=SimpleNamespace(caps={}), stt=object(), tts=None)
        eng.stream_stt = _FakeStream()
        eng.on_partial = partials.append
        asyncio.run(eng.send_realtime_input(audio=b"\x00\x01" * 160))
        self.assertEqual(partials, ["open youtube"])


if __name__ == "__main__":
    unittest.main()
