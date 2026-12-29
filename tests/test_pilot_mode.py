"""Focused tests for Silent, Low-Latency Pilot Mode.

Follows AGENTS.md guardrails:
  - Uses memory.config_manager.use_temp_config() for all config mutations.
  - Redirects AuditLog to a temporary directory (never touches memory/ultron_audit.db).
  - Never sets manual_hardware_verified=True or modifies production config.
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image

from core import confirm, screenact, screenview
from core.ultron import audit, dsl, fastpath, loop as lmod, perception, pilot, router as rmod, stop as stop_mod, vision_fallback as vf
from memory import config_manager as cm


def _make_view(elements=(), *, app="notepad.exe", title="Untitled"):
    return screenview.View(
        app=app,
        title=title,
        pid=999999,
        bounds=(0, 0, 800, 600),
        elements=list(elements),
        source="uia",
        degraded=False,
    )


def _make_snap(elements=(), *, hwnd=101, title="Untitled", image=None, thumb=None, at_ms=None):
    img = image if image is not None else Image.new("RGB", (800, 600), (240, 240, 240))
    return perception.Snapshot(
        at_ms=float(at_ms if at_ms is not None else time.monotonic() * 1000.0),
        hwnd=hwnd,
        pid=999999,
        app="notepad.exe",
        title=title,
        view=_make_view(elements, title=title),
        image=img,
        monitor={"left": 0, "top": 0, "width": 800, "height": 600},
        px_per_unit=1.0,
        thumb=thumb if thumb is not None else np.zeros((40, 64), dtype=np.uint8),
    )


class _DummyPlayer:
    def __init__(self) -> None:
        self.logs: list[str] = []
        self.statuses: list[tuple[str, str, str]] = []
        self.said: list[str] = []
        self.muted = False

    def write_log(self, msg: str) -> None:
        self.logs.append(str(msg))

    def set_ultron_status(self, mode: str, state: str, detail: str = "") -> None:
        self.statuses.append((mode, state, detail))

    def request_say(self, msg: str) -> None:
        self.said.append(str(msg))

    def set_state(self, _state: str) -> None:
        pass


class _DummySession:
    def __init__(self, responses=()) -> None:
        self.responses = list(responses)
        self.sent_content: list[dict] = []

    async def send_client_content(self, **kwargs) -> None:
        self.sent_content.append(kwargs)

    async def receive(self):
        for r in self.responses:
            yield r


class _FakeSnapshotter:
    def __init__(self, warm_snap=None) -> None:
        self.warm_snap = warm_snap
        self.kicked: list[str] = []
        self.take_calls = 0
        self.read_now_calls = 0

    def kick(self, reason: str = "") -> bool:
        self.kicked.append(reason)
        return True

    def take(self, **_kw):
        self.take_calls += 1
        snap, self.warm_snap = self.warm_snap, None
        return snap

    def read_now(self, **_kw):
        self.read_now_calls += 1
        return _make_snap()


class TestPilotConfigAndDefaults(unittest.TestCase):
    def test_safe_defaults_and_temp_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "api_keys.json"
            with cm.use_temp_config(cfg_path):
                self.assertFalse(cm.get_ultron_enabled())
                self.assertFalse(cm.get_pilot_mode())
                self.assertFalse(pilot.is_pilot_mode())

                cm.set_pilot_mode(True)
                self.assertTrue(cm.get_pilot_mode())
                self.assertTrue(pilot.is_pilot_mode())
                # Setting pilot_mode must never flip ultron_enabled on.
                self.assertFalse(cm.get_ultron_enabled())

                cm.set_pilot_mode(False)
                self.assertFalse(cm.get_pilot_mode())

    def test_vision_task_wires_adapters_and_keeps_restricted_mode(self) -> None:
        from actions import vision_task as vt
        vt._reset_for_tests()
        try:
            with tempfile.TemporaryDirectory() as td:
                aud_path = Path(td) / "audit.db"
                aud = audit.AuditLog(db_path=aud_path)
                try:
                    with patch("core.ultron.audit.get_audit_log", return_value=aud):
                        eng, err = vt._get_ultron_engine()
                        self.assertEqual(err, "")
                        self.assertIsNotNone(eng)
                        self.assertFalse(eng.manual_hardware_verified)
                        self.assertTrue(eng.restricted_mode)
                        self.assertIsNone(eng._say_fn)
                        self.assertIsNotNone(eng._open_app_fn)
                        self.assertIsNotNone(eng._browser_fn)
                        self.assertIsNotNone(eng._ocr_candidates_fn)
                finally:
                    aud.close()
        finally:
            vt._reset_for_tests()


class TestPilotCoordinator(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self._aud = audit.AuditLog(db_path=Path(self._td.name) / "audit.db")
        pilot.reset_partial_state()
        confirm.clear_all()

    def tearDown(self) -> None:
        confirm.clear_all()
        confirm.bind(None, None, None)
        screenact.set_halt_fn(None)
        pilot.reset_partial_state()
        self._aud.close()
        self._td.cleanup()

    def test_fastpath_tier1_zero_llm_and_silent(self) -> None:
        player = _DummyPlayer()
        engine_called = False

        def _should_not_run(*_a, **_kw):
            nonlocal engine_called
            engine_called = True
            return "status=started"

        with patch.object(fastpath.screenact, "press", return_value=screenact.Act(ok=True, action="press")):
            res = pilot.dispatch(
                "next tab",
                player=player,
                audit_log=self._aud,
                run_task_fn=_should_not_run,
            )

        self.assertTrue(res["handled"])
        self.assertEqual(res["tier"], "fastpath")
        self.assertEqual(res["status"], "success")
        self.assertFalse(engine_called)
        self.assertEqual(player.said, [])
        self.assertTrue(any(st[0] == "PILOT" for st in player.statuses))

    def test_close_tab_still_requires_confirmation(self) -> None:
        player = _DummyPlayer()
        confirm.bind(lambda *_a: None, lambda: None, lambda *_a: None)
        res = pilot.dispatch("close tab", player=player, audit_log=self._aud)
        self.assertEqual(res["tier"], "fastpath")
        self.assertEqual(res["status"], "confirm_pending")
        self.assertIsNotNone(confirm.pending_info())
        self.assertEqual(player.said, [])

    def test_partial_prep_kicks_snapshot_and_cancels_on_diverge(self) -> None:
        snapper = _FakeSnapshotter()
        cancelled: list[str] = []

        p1 = pilot.prepare_from_partial(
            "open note",
            snapshotter=snapper,
            cancel_fn=lambda r: cancelled.append(r) or True,
        )
        self.assertTrue(p1.kicked)
        self.assertFalse(p1.diverged)
        self.assertEqual(snapper.kicked, ["partial"])

        # Extending prefix does not diverge or cancel.
        p2 = pilot.prepare_from_partial(
            "open notepad",
            snapshotter=snapper,
            cancel_fn=lambda r: cancelled.append(r) or True,
        )
        self.assertFalse(p2.diverged)
        self.assertIsNotNone(p2.matched_fastpath)
        self.assertEqual(p2.matched_fastpath.kind, "open_app")
        self.assertEqual(cancelled, [])

        # Diverging utterance cancels stale in-flight request.
        p3 = pilot.prepare_from_partial(
            "scroll down",
            snapshotter=snapper,
            cancel_fn=lambda r: cancelled.append(r) or True,
        )
        self.assertTrue(p3.diverged)
        self.assertEqual(cancelled, ["partial_diverged"])
        self.assertIsNotNone(p3.matched_fastpath)
        self.assertEqual(p3.matched_fastpath.kind, "scroll")

    def test_latched_mouse_takeover_rearms_for_next_user_command(self) -> None:
        cursor = {"pos": (100, 100)}
        stp = stop_mod.StopController(
            key_down_fn=lambda _vk: False,
            cursor_pos_fn=lambda: cursor["pos"],
            release_fn=lambda: [],
            audit_log=self._aud,
        )
        stp.attach()
        try:
            # Command 1 cancelled by mouse takeover -> StopController stays latched.
            stp.trigger("mouse_takeover_1681px", broadcast_arbitrator=False)
            self.assertTrue(stp.is_stopped())
            self.assertTrue(screenact.is_halted())

            # Cursor moved before the next command; re-arm must re-baseline to it.
            cursor["pos"] = (500, 400)

            # Safety check: while an active worker is running, re-arm MUST NOT clear stop.
            with patch("actions.vision_task._active_running", return_value=True):
                self.assertFalse(pilot.rearm_stop_if_idle(stop_ctrl=stp))
                self.assertTrue(stp.is_stopped())

            # Once idle, brand-new command ("Open notepad") re-arms and runs cleanly.
            player = _DummyPlayer()
            with patch("actions.vision_task._active_running", return_value=False), \
                 patch("actions.open_app.open_app", return_value="status=done app=notepad") as mock_open:
                res = pilot.dispatch("Open notepad", player=player, audit_log=self._aud, stop_ctrl=stp)

            self.assertFalse(stp.is_stopped())
            self.assertFalse(screenact.is_halted())
            self.assertEqual(stp._prev_mouse_pos, (500, 400))
            self.assertEqual(res["tier"], "fastpath")
            self.assertEqual(res["status"], "success")
            mock_open.assert_called_once()
        finally:
            stp.detach()
            screenact.set_halt_fn(None)


class TestExecutionEngineSpeculativeAndVisionFallback(unittest.TestCase):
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
        confirm.bind(None, None, None)
        self._aud.close()
        self._td.cleanup()

    def test_engine_consumes_warm_snapshot_from_take(self) -> None:
        warm = _make_snap()
        snapper = _FakeSnapshotter(warm_snap=warm)
        rtr = rmod.ModelRouter(stream_fn=lambda _m, _s, _p, _ev: iter(['done "ok"\n']))
        eng = lmod.ExecutionEngine(
            router=rtr,
            snapshotter=snapper,
            stop_ctrl=self._stop,
            audit_log=self._aud,
            manual_hardware_verified=False,
        )
        res = eng.run("check screen", allow_fastpath=False, max_rounds=1)
        self.assertEqual(snapper.take_calls, 1)
        self.assertEqual(snapper.read_now_calls, 0)
        self.assertIn(res.status, (lmod.STATUS_CHANGED_UNVERIFIED, lmod.STATUS_UNVERIFIABLE, lmod.STATUS_SUCCESS))

    def test_point_uses_multimodal_fallback_only_on_label_miss(self) -> None:
        el = screenview.Element(
            eid=1, role="button", name="Submit", value="",
            left=20, top=30, width=100, height=40, enabled=True,
        )
        snap = _make_snap([el])
        snapper = _FakeSnapshotter(warm_snap=snap)
        seen_prompts: list = []

        def _stream(_m, _s, prompt, _ev):
            seen_prompts.append(prompt)
            # First call is planner emitting point for a visual description that misses label match.
            if len(seen_prompts) == 1:
                return iter(['point "blue action button"\n'])
            # Second call is Tier 3 multimodal mark selector receiving [img_part, prompt_text].
            return iter(["1"])

        rtr = rmod.ModelRouter(stream_fn=_stream)
        eng = lmod.ExecutionEngine(
            router=rtr,
            snapshotter=snapper,
            stop_ctrl=self._stop,
            audit_log=self._aud,
            manual_hardware_verified=False,
        )

        with patch.object(screenact, "click", return_value=screenact.Act(ok=True, action="click")) as mock_click:
            res = eng.run("click the blue action button", allow_fastpath=False, max_rounds=1)

        self.assertEqual(len(seen_prompts), 2)
        self.assertIsInstance(seen_prompts[1], list)
        self.assertEqual(len(seen_prompts[1]), 2)
        mock_click.assert_called_once()
        pt_arg = mock_click.call_args.args[0]
        self.assertIsInstance(pt_arg, screenact.Point)
        self.assertEqual(pt_arg.origin, "vision")
        self.assertEqual((pt_arg.x, pt_arg.y), (70, 50))
        self.assertEqual(res.steps[0].status, lmod.STATUS_CHANGED_UNVERIFIED)

    def test_point_label_hit_skips_multimodal_fallback(self) -> None:
        el = screenview.Element(
            eid=1, role="button", name="Submit", value="",
            left=20, top=30, width=100, height=40, enabled=True,
        )
        snap = _make_snap([el])
        snapper = _FakeSnapshotter(warm_snap=snap)
        seen_prompts: list = []

        def _stream(_m, _s, prompt, _ev):
            seen_prompts.append(prompt)
            return iter(['point "Submit"\n'])

        rtr = rmod.ModelRouter(stream_fn=_stream)
        eng = lmod.ExecutionEngine(
            router=rtr,
            snapshotter=snapper,
            stop_ctrl=self._stop,
            audit_log=self._aud,
            manual_hardware_verified=False,
        )

        with patch.object(screenact, "click", return_value=screenact.Act(ok=True, action="click")):
            eng.run("click Submit", allow_fastpath=False, max_rounds=1)

        # Only planner prompt ran; NO vision fallback call was made.
        self.assertEqual(len(seen_prompts), 1)

    def test_point_multimodal_still_enforces_mark_resolve_safety(self) -> None:
        el = screenview.Element(
            eid=1, role="button", name="Confirm", value="",
            left=20, top=30, width=100, height=40, enabled=True,
        )
        snap = _make_snap([el], hwnd=101, title="Editor", thumb=np.zeros((40, 64), dtype=np.uint8))
        mm = vf.build_mark_map(
            snap.image,
            [{"label": "Confirm", "left": 20, "top": 30, "width": 100, "height": 40}],
            hwnd=101, title="Editor", monitor=snap.monitor, thumb=snap.thumb,
        )
        # Drift snapshot so mm.resolve() must reject even though router returns valid mark #1.
        drifted_snap = _make_snap(
            [el], hwnd=101, title="Editor", thumb=np.full((40, 64), 200, dtype=np.uint8),
        )
        cmd = dsl.Command(verb="point", args={"target": "mystery button"}, raw='point "mystery button"')
        rtr = rmod.ModelRouter(stream_fn=lambda _m, _s, _p, _ev: iter(["1"]))
        eng = lmod.ExecutionEngine(
            router=rtr,
            snapshotter=_FakeSnapshotter(),
            stop_ctrl=self._stop,
            audit_log=self._aud,
            manual_hardware_verified=False,
        )
        with patch.object(screenact, "click") as mock_click:
            rec, _reobs, _aw = eng._dispatch_allowed(
                cmd, drifted_snap, None, mm, epoch=0, run_cancel=threading.Event(),
            )
        mock_click.assert_not_called()
        self.assertEqual(rec.status, lmod.STATUS_FAILED)
        self.assertIn("changed significantly", rec.detail)

    def test_point_multimodal_rejects_invalid_or_unknown_mark(self) -> None:
        el = screenview.Element(
            eid=1, role="button", name="Save", value="",
            left=20, top=30, width=100, height=40, enabled=True,
        )
        snap = _make_snap([el])
        mm = vf.build_mark_map(
            snap.image,
            [{"label": "Save", "left": 20, "top": 30, "width": 100, "height": 40}],
            hwnd=101, title="Untitled", monitor=snap.monitor, thumb=snap.thumb,
        )
        for bad_reply in ("99", "click mark 1 please", "none"):
            rtr = rmod.ModelRouter(stream_fn=lambda _m, _s, _p, _ev, r=bad_reply: iter([r]))
            eng = lmod.ExecutionEngine(
                router=rtr, snapshotter=_FakeSnapshotter(),
                stop_ctrl=self._stop, audit_log=self._aud,
            )
            mid, err = eng._select_visual_mark(
                "something", mm, snap, epoch=0, run_cancel=threading.Event(),
            )
            self.assertIsNone(mid, f"expected None for {bad_reply!r}")
            self.assertTrue(err)


class TestMainPilotRoutingAndSuppression(unittest.TestCase):
    def _make_stub_live(self, responses=()):
        import main as main_mod
        obj = object.__new__(main_mod.JarvisLive)
        obj.ui = _DummyPlayer()
        obj.session = _DummySession(responses=responses)
        obj.audio_in_queue = asyncio.Queue()
        obj._loop = asyncio.new_event_loop()
        obj._interrupted = False
        obj._wake_enabled = False
        obj._awake = True
        obj._last_user_speech = 0.0
        obj._last_out_logged = ""
        obj._session_log = []
        obj._dashboard = None
        obj._asst_name = "VISION"
        obj._turn_done_event = None
        obj._resume_handle = None
        obj._vision_close_pending = False
        obj._vision_busy = False
        obj._visemes = SimpleNamespace(feed_text=lambda _t: None, reset=lambda: None)
        obj._clear_stall = lambda: None
        obj._maybe_voice_stop = lambda _t, _src="voice_stop": False
        return obj

    def test_text_command_routes_to_pilot_without_send_client_content(self) -> None:
        live = self._make_stub_live()
        dispatched: list[str] = []
        live._dispatch_pilot = lambda txt, source="pilot": dispatched.append(txt) or True
        try:
            with tempfile.TemporaryDirectory() as td:
                with cm.use_temp_config(Path(td) / "api_keys.json"):
                    cm.set_pilot_mode(True)
                    live._on_text_command("next tab")
            self.assertEqual(dispatched, ["next tab"])
            self.assertEqual(live.session.sent_content, [])
        finally:
            live._loop.close()

    def test_voice_pilot_toggle_phrases_and_no_false_positives(self) -> None:
        live = self._make_stub_live()
        ui_syncs: list[bool] = []
        live.ui.set_pilot_mode_ui = lambda val: ui_syncs.append(bool(val))
        dispatched: list[str] = []
        live._dispatch_pilot = lambda txt, source="pilot": dispatched.append(txt) or True
        on_phrases = (
            "pilot mode on",
            "enable pilot mode",
            "turn on pilot mode",
            "start pilot mode",
            "Turn ON pilot mode!",
        )
        off_phrases = (
            "pilot mode off",
            "disable pilot mode",
            "turn off pilot mode",
            "stop pilot mode",
            "normal mode",
            "Normal mode.",
        )
        conversational = (
            "tell me about the pilot episode",
            "is this normal behavior",
            "what is normal mode in vim",
            "turn on pilot mode later",
            "pilot mode on please check email",
            "I want a normal response",
        )
        try:
            with tempfile.TemporaryDirectory() as td:
                with cm.use_temp_config(Path(td) / "api_keys.json"):
                    for phrase in on_phrases:
                        cm.set_pilot_mode(False)
                        live._on_text_command(phrase)
                        self.assertTrue(cm.get_pilot_mode(), f"expected ON for {phrase!r}")
                    for phrase in off_phrases:
                        cm.set_pilot_mode(True)
                        live._on_text_command(phrase)
                        self.assertFalse(cm.get_pilot_mode(), f"expected OFF for {phrase!r}")
                    self.assertEqual(dispatched, [])
                    self.assertEqual(live.session.sent_content, [])
                    self.assertTrue(any("Pilot Mode ON" in ln for ln in live.ui.logs))
                    self.assertTrue(any("Pilot Mode OFF" in ln for ln in live.ui.logs))

                    # Conversational phrases must NEVER toggle Pilot Mode.
                    cm.set_pilot_mode(False)
                    for phrase in conversational:
                        self.assertFalse(live._maybe_voice_pilot_toggle(phrase), f"false toggle for {phrase!r}")
                        self.assertFalse(cm.get_pilot_mode())
                    cm.set_pilot_mode(True)
                    for phrase in conversational:
                        self.assertFalse(live._maybe_voice_pilot_toggle(phrase), f"false toggle for {phrase!r}")
                        self.assertTrue(cm.get_pilot_mode())
                    self.assertTrue(ui_syncs)
        finally:
            live._loop.close()

    def test_receive_audio_voice_toggle_short_circuits_dispatch(self) -> None:
        dispatched: list[str] = []
        r1 = SimpleNamespace(
            data=None,
            server_content=SimpleNamespace(
                output_transcription=None,
                input_transcription=SimpleNamespace(text="pilot mode off"),
                turn_complete=True,
            ),
            tool_call=None,
            session_resumption_update=None,
        )
        live = self._make_stub_live(responses=[r1])
        ui_syncs: list[bool] = []
        live.ui.set_pilot_mode_ui = lambda val: ui_syncs.append(bool(val))
        live._dispatch_pilot = lambda txt, source="pilot": dispatched.append(txt) or True

        async def _run():
            orig_recv = live.session.receive
            called = False

            async def _once():
                nonlocal called
                if called:
                    raise asyncio.CancelledError()
                called = True
                async for item in orig_recv():
                    yield item

            live.session.receive = _once
            try:
                await live._receive_audio()
            except asyncio.CancelledError:
                pass

        try:
            with tempfile.TemporaryDirectory() as td:
                with cm.use_temp_config(Path(td) / "api_keys.json"):
                    cm.set_pilot_mode(True)
                    asyncio.run(_run())
                    self.assertFalse(cm.get_pilot_mode())
            self.assertEqual(dispatched, [])
            self.assertEqual(ui_syncs, [False])
        finally:
            live._loop.close()

    def test_dashboard_command_routes_to_pilot_without_send_client_content(self) -> None:
        live = self._make_stub_live()
        dispatched: list[str] = []
        live._dispatch_pilot = lambda txt, source="pilot": dispatched.append(txt) or True

        async def _run():
            q: asyncio.Queue = asyncio.Queue()
            await q.put("scroll down")
            live._dashboard = SimpleNamespace(_command_queue=q)
            task = asyncio.create_task(live._process_dashboard_commands())
            await asyncio.sleep(0.05)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        try:
            with tempfile.TemporaryDirectory() as td:
                with cm.use_temp_config(Path(td) / "api_keys.json"):
                    cm.set_pilot_mode(True)
                    asyncio.run(_run())
            self.assertEqual(dispatched, ["scroll down"])
            self.assertEqual(live.session.sent_content, [])
        finally:
            live._loop.close()

    def test_receive_audio_suppresses_tts_kicks_partial_and_dispatches_turn(self) -> None:
        partials: list[str] = []
        dispatched: list[str] = []
        r1 = SimpleNamespace(
            data=b"\x01\x02" * 2400,
            server_content=SimpleNamespace(
                output_transcription=SimpleNamespace(text="Opening it now."),
                input_transcription=SimpleNamespace(text="open note"),
                turn_complete=False,
            ),
            tool_call=None,
            session_resumption_update=None,
        )
        r2 = SimpleNamespace(
            data=b"\x03\x04" * 1200,
            server_content=SimpleNamespace(
                output_transcription=None,
                input_transcription=SimpleNamespace(text="pad"),
                turn_complete=True,
            ),
            tool_call=None,
            session_resumption_update=None,
        )
        live = self._make_stub_live(responses=[r1, r2])
        live._prepare_pilot_partial = lambda txt: partials.append(txt)
        live._dispatch_pilot = lambda txt, source="pilot": dispatched.append(txt) or True

        async def _run():
            live.audio_in_queue = asyncio.Queue()
            # _receive_audio loops forever; stop after generator is exhausted once.
            orig_recv = live.session.receive
            called = False

            async def _once():
                nonlocal called
                if called:
                    raise asyncio.CancelledError()
                called = True
                async for item in orig_recv():
                    yield item

            live.session.receive = _once
            try:
                await live._receive_audio()
            except asyncio.CancelledError:
                pass

        try:
            with tempfile.TemporaryDirectory() as td:
                with cm.use_temp_config(Path(td) / "api_keys.json"):
                    cm.set_pilot_mode(True)
                    asyncio.run(_run())
            self.assertTrue(live.audio_in_queue.empty(), "Pilot Mode must suppress audio_in_queue")
            self.assertEqual(partials, ["open note", "open note pad"])
            self.assertEqual(dispatched, ["open note pad"])
            # Output transcription voice reply must NOT be logged.
            self.assertFalse(any("Opening it now" in ln for ln in live.ui.logs))
        finally:
            live._loop.close()


class TestPipelinePartialSeam(unittest.TestCase):
    def test_pipeline_engine_has_on_partial_noop_seam(self) -> None:
        from providers.engine_pipeline import PipelineEngine
        eng = PipelineEngine(llm=SimpleNamespace(caps={}), stt=None, tts=None)
        self.assertIsNone(eng.on_partial)


if __name__ == "__main__":
    unittest.main()
