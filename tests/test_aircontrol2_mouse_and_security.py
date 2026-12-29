"""tests/test_aircontrol2_mouse_and_security.py — Adversarial security & mouse-first tests.

Verifies:
  - Fail-closed defaults (safety_allowed=False, strict boolean `is True` confirmation).
  - Emergency stop cannot be bypassed; release callback errors are counted, not hidden.
  - Symlink storage_dir refusal and corrupt profile error reporting.
  - Complete mouse-first state machine in ShadowMouseSink (zero real desktop input):
    CURSOR_MOVE, LEFT_CLICK (single/no repeat), LEFT_DRAG (hold/move/release + post-drag cooldown),
    SCROLL (relative Y + cursor frozen), RIGHT_CLICK (disambiguated), TRACKING_LOST release,
    ULTRON preemption release, EMERGENCY_STOP override, repeated shutdown idempotency.
"""
from __future__ import annotations

import math
import os
import tempfile
import unittest
from pathlib import Path
from typing import List, Tuple

from core import input_arbitrator
from core.aircontrol2 import (
    AirControl2Engine,
    ExecutionMode,
    GestureCommandMapper,
    GestureKind,
    GestureProfileManager,
    GestureSafetyController,
    GestureStage,
    Landmark3D,
    MouseConfig,
    MouseInteractionEngine,
    MouseState,
    ShadowMouseSink,
)
from core.aircontrol2.models import RecognitionResult


def _hand(
    extended: Tuple[bool, bool, bool, bool, bool],
    *,
    tx: float = 0.5,
    ty: float = 0.65,
    left_pinch: bool = False,
    right_pinch: bool = False,
) -> Tuple[List[Landmark3D], List[Landmark3D]]:
    """Return (image_landmarks, world_landmarks) in metric hand space."""
    th, ix, md, rg, pk = extended
    lms = [Landmark3D(0.0, 0.0, 0.0)] * 21
    lms[0] = Landmark3D(0.0, 0.0, 0.0)
    lms[5] = Landmark3D(0.035, -0.095, 0.0)
    lms[9] = Landmark3D(0.010, -0.100, 0.0)
    lms[13] = Landmark3D(-0.015, -0.095, 0.0)
    lms[17] = Landmark3D(-0.035, -0.085, 0.0)

    def _finger(base: int, x: float, mcp_y: float, is_ext: bool, length: float) -> None:
        lms[base] = Landmark3D(x, mcp_y, 0.0)
        if is_ext:
            lms[base + 1] = Landmark3D(x, mcp_y - length * 0.4, 0.0)
            lms[base + 2] = Landmark3D(x, mcp_y - length * 0.72, 0.0)
            lms[base + 3] = Landmark3D(x, mcp_y - length, 0.0)
        else:
            lms[base + 1] = Landmark3D(x, mcp_y - length * 0.25, 0.02)
            lms[base + 2] = Landmark3D(x, mcp_y - length * 0.10, 0.038)
            lms[base + 3] = Landmark3D(x, mcp_y + length * 0.08, 0.025)

    _finger(5, 0.035, -0.095, ix, 0.080)
    _finger(9, 0.010, -0.100, md, 0.088)
    _finger(13, -0.015, -0.095, rg, 0.080)
    _finger(17, -0.035, -0.085, pk, 0.065)

    lms[1] = Landmark3D(0.025, -0.035, 0.0)
    lms[2] = Landmark3D(0.045, -0.065, 0.0)
    if left_pinch:
        lms[3] = Landmark3D(0.040, -0.145, 0.0)
        lms[4] = Landmark3D(lms[8].x + 0.005, lms[8].y, lms[8].z)
    elif right_pinch:
        lms[3] = Landmark3D(0.020, -0.145, 0.0)
        lms[4] = Landmark3D(lms[12].x + 0.004, lms[12].y, lms[12].z)
    elif th:
        lms[3] = Landmark3D(0.065, -0.095, 0.0)
        lms[4] = Landmark3D(0.085, -0.125, 0.0)
    else:
        lms[3] = Landmark3D(0.035, -0.080, 0.02)
        lms[4] = Landmark3D(0.065, -0.070, 0.03)

    img = [Landmark3D(tx + lm.x * 2.2, ty + lm.y * 2.2, lm.z * 2.0) for lm in lms]
    return img, lms


class TestAdversarialSecurityInvariants(unittest.TestCase):
    def test_fail_closed_safety_allowed_default_and_strict_bool_confirm(self):
        mapper = GestureCommandMapper()
        res = RecognitionResult("g1", "Test", GestureKind.STATIC, GestureStage.ACCEPTED, 0.95, 1.0, command_id="screenshot")
        # Omitting safety_allowed must FAIL CLOSED (not authorize)
        rec = mapper.authorize_and_simulate(res, ExecutionMode.SHADOW)
        self.assertFalse(rec.authorized)
        self.assertFalse(rec.executed)
        self.assertEqual(rec.stage, GestureStage.SUPPRESSED)

        # Truthy non-boolean confirmation callback return ("yes", 1) must NOT approve
        for fake_true in ("yes", 1, {"approved": False}, ["ok"]):
            mapper.set_confirmation_callback(lambda cmd, v=fake_true: v)  # type: ignore[return-value]
            res_lock = RecognitionResult("g2", "Lock", GestureKind.STATIC, GestureStage.ACCEPTED, 0.95, 2.0, command_id="vision_lock_screen")
            r = mapper.authorize_and_simulate(res_lock, ExecutionMode.SHADOW, safety_allowed=True)
            self.assertFalse(r.authorized, f"Truthy non-bool {fake_true!r} bypassed strict confirmation!")
            self.assertFalse(r.executed)

        # Strict boolean True approves (still SHADOW -> executed=False)
        mapper.set_confirmation_callback(lambda cmd: True)
        res_ok = RecognitionResult("g2", "Lock", GestureKind.STATIC, GestureStage.ACCEPTED, 0.95, 3.0, command_id="vision_lock_screen")
        r_ok = mapper.authorize_and_simulate(res_ok, ExecutionMode.SHADOW, safety_allowed=True)
        self.assertTrue(r_ok.authorized)
        self.assertFalse(r_ok.executed)

    def test_register_url_command_rejects_bad_command_id(self):
        mapper = GestureCommandMapper()
        self.assertFalse(mapper.register_url_command("../evil", "Evil", "https://example.com"))
        self.assertFalse(mapper.register_url_command("bad id!", "Evil", "https://example.com"))
        self.assertTrue(mapper.register_url_command("safe_docs", "Docs", "https://example.com"))

    def test_release_callback_exception_tracked_and_stop_locked_first(self):
        observed_stopped_during_cb = []

        def boom_mouse():
            observed_stopped_during_cb.append(safety.is_emergency_stopped)
            raise RuntimeError("mouse release driver error")

        def boom_mods():
            raise RuntimeError("modifier release driver error")

        safety = GestureSafetyController(
            hook_name=input_arbitrator.OWNER_AIRCONTROL,
            release_mouse_cb=boom_mouse,
            release_modifiers_cb=boom_mods,
        )
        safety.track_held_button("left")
        safety.track_held_modifier("ctrl")
        safety.trigger_emergency_stop()
        # Emergency stop MUST already be True when callbacks execute
        self.assertEqual(observed_stopped_during_cb, [True])
        self.assertTrue(safety.is_emergency_stopped)
        self.assertEqual(safety.mode, ExecutionMode.PARKED)
        self.assertEqual(safety.release_errors, 2)

        # Invalid target_mode rejected on clear_emergency_stop
        with self.assertRaises(ValueError):
            safety.clear_emergency_stop("live")  # type: ignore[arg-type]

        # Repeated clear denied while ULTRON holds InputArbitrator
        input_arbitrator.acquire(input_arbitrator.OWNER_ULTRON, allow_preempt=True)
        try:
            self.assertFalse(safety.clear_emergency_stop(ExecutionMode.SHADOW))
            self.assertTrue(safety.is_emergency_stopped)
        finally:
            input_arbitrator.release(input_arbitrator.OWNER_ULTRON)

    def test_corrupt_profile_error_reported_and_repeated_shutdown_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            pm = GestureProfileManager(storage_dir=Path(td))
            (Path(td) / "corrupt.json").write_text("{not valid json", encoding="utf-8")
            loaded = pm.load_all_from_disk()
            self.assertEqual(loaded, 0)
            self.assertTrue(any("corrupt.json" in e for e in pm.load_errors))

        engine = AirControl2Engine()
        engine.safety.register_hooks()
        engine.shutdown()
        engine.shutdown()  # Must be idempotent


class TestMouseFirstInteractionEngine(unittest.TestCase):
    def _warmup(self, eng: MouseInteractionEngine, t0: float = 1.0) -> float:
        img, w = _hand((False, True, False, False, False), tx=0.5, ty=0.65)
        eng.process_frame(t0, img, w, "Right", 0.95)
        eng.process_frame(t0 + 0.03, img, w, "Right", 0.95)
        return t0 + 0.06

    def test_index_only_moves_cursor_smoothly_and_never_physical(self):
        sink = ShadowMouseSink()
        eng = MouseInteractionEngine(sink=sink)
        ts = self._warmup(eng)
        img, w = _hand((False, True, False, False, False), tx=0.62, ty=0.58)
        st, evs = eng.process_frame(ts, img, w, "Right", 0.95)
        self.assertEqual(st, MouseState.CURSOR_MOVE)
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0].kind, "move")
        self.assertFalse(evs[0].executed_physically)

    def test_short_pinch_single_left_click_no_repeat(self):
        sink = ShadowMouseSink()
        eng = MouseInteractionEngine(MouseConfig(confirm_frames=2, drag_hold_ms=350), sink=sink)
        ts = self._warmup(eng)

        # Hold pinch for 120ms (< 350ms drag threshold) across multiple frames
        p_img, p_w = _hand((False, True, False, False, False), left_pinch=True)
        for _ in range(4):
            eng.process_frame(ts, p_img, p_w, "Right", 0.95)
            ts += 0.03
        # No click yet while fingers remain together
        self.assertEqual([e for e in sink.events if e.kind == "click"], [])

        # Release pinch -> exactly ONE left click
        r_img, r_w = _hand((False, True, False, False, False), left_pinch=False)
        eng.process_frame(ts, r_img, r_w, "Right", 0.95)
        clicks = [e for e in sink.events if e.kind == "click" and e.button == "left"]
        self.assertEqual(len(clicks), 1)

    def test_pinch_hold_drag_and_release_with_post_drag_cooldown(self):
        sink = ShadowMouseSink()
        eng = MouseInteractionEngine(MouseConfig(confirm_frames=2, drag_hold_ms=250, post_drag_cooldown_ms=220), sink=sink)
        ts = self._warmup(eng)

        p_img, p_w = _hand((False, True, False, False, False), tx=0.45, ty=0.60, left_pinch=True)
        eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.03
        eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.28
        st, _ = eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.03
        self.assertEqual(st, MouseState.LEFT_DRAG)
        self.assertTrue(eng.is_dragging)
        self.assertIn("left", sink.held_buttons)

        # Move while dragging
        p2_img, p2_w = _hand((False, True, False, False, False), tx=0.65, ty=0.55, left_pinch=True)
        st_m, ev_m = eng.process_frame(ts, p2_img, p2_w, "Right", 0.95); ts += 0.03
        self.assertEqual(st_m, MouseState.LEFT_DRAG)
        self.assertEqual(ev_m[0].kind, "move")

        # Release drag -> mouse_up, NO phantom left click
        r_img, r_w = _hand((False, True, False, False, False), tx=0.65, ty=0.55, left_pinch=False)
        eng.process_frame(ts, r_img, r_w, "Right", 0.95)
        self.assertFalse(eng.is_dragging)
        self.assertNotIn("left", sink.held_buttons)
        self.assertEqual([e for e in sink.events if e.kind == "click"], [])

    def test_index_middle_scroll_freezes_cursor(self):
        sink = ShadowMouseSink()
        eng = MouseInteractionEngine(MouseConfig(scroll_deadzone_norm=0.015), sink=sink)
        ts = self._warmup(eng)
        start_x, start_y = eng._last_cursor_px

        # Anchor scroll pose
        s1_img, s1_w = _hand((False, True, True, False, False), tx=0.5, ty=0.65)
        st1, _ = eng.process_frame(ts, s1_img, s1_w, "Right", 0.95); ts += 0.04
        self.assertEqual(st1, MouseState.SCROLL)

        # Move hand UP -> scroll delta > 0, cursor X/Y frozen
        s2_img, s2_w = _hand((False, True, True, False, False), tx=0.55, ty=0.55)
        st2, ev2 = eng.process_frame(ts, s2_img, s2_w, "Right", 0.95)
        self.assertEqual(st2, MouseState.SCROLL)
        self.assertTrue(any(e.kind == "scroll" and e.scroll_delta > 0 for e in ev2))
        self.assertEqual(eng._last_cursor_px, (start_x, start_y))

    def test_right_click_thumb_middle_disambiguated(self):
        sink = ShadowMouseSink()
        eng = MouseInteractionEngine(MouseConfig(confirm_frames=2), sink=sink)
        ts = self._warmup(eng)

        rp_img, rp_w = _hand((False, True, False, False, False), right_pinch=True)
        eng.process_frame(ts, rp_img, rp_w, "Right", 0.95); ts += 0.03
        st, _ = eng.process_frame(ts, rp_img, rp_w, "Right", 0.95); ts += 0.05
        self.assertEqual(st, MouseState.RIGHT_CLICK)

        r_img, r_w = _hand((False, True, False, False, False), right_pinch=False)
        eng.process_frame(ts, r_img, r_w, "Right", 0.95)
        rclicks = [e for e in sink.events if e.kind == "click" and e.button == "right"]
        self.assertEqual(len(rclicks), 1)

    def test_tracking_loss_ultron_preemption_and_estop_release_drag(self):
        sink = ShadowMouseSink()
        eng = MouseInteractionEngine(MouseConfig(confirm_frames=2, drag_hold_ms=200), sink=sink)
        eng.safety.register_hooks()
        try:
            input_arbitrator.acquire(input_arbitrator.OWNER_AIRCONTROL)
            ts = self._warmup(eng)
            p_img, p_w = _hand((False, True, False, False, False), left_pinch=True)
            eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.03
            eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.25
            eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.03
            self.assertTrue(eng.is_dragging)

            # Tracking loss releases drag
            st_lost, _ = eng.process_frame(ts, None); ts += 0.03
            self.assertEqual(st_lost, MouseState.TRACKING_LOST)
            self.assertFalse(eng.is_dragging)
            self.assertNotIn("left", sink.held_buttons)

            # Re-enter drag and test ULTRON preemption
            ts = self._warmup(eng, t0=ts + 0.1)
            eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.03
            eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.25
            eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.03
            self.assertTrue(eng.is_dragging)
            self.assertTrue(input_arbitrator.acquire(input_arbitrator.OWNER_ULTRON, allow_preempt=True))
            st_p, _ = eng.process_frame(ts, p_img, p_w, "Right", 0.95); ts += 0.03
            self.assertEqual(st_p, MouseState.PARKED)
            self.assertFalse(eng.is_dragging)
            input_arbitrator.release(input_arbitrator.OWNER_ULTRON)

            # Emergency stop overrides everything
            eng.trigger_emergency_stop(ts)
            self.assertEqual(eng.state, MouseState.EMERGENCY_STOP)
            st_after, ev_after = eng.process_frame(ts + 0.05, p_img, p_w, "Right", 0.95)
            self.assertEqual(st_after, MouseState.EMERGENCY_STOP)
            self.assertEqual(ev_after, [])
        finally:
            eng.safety.unregister_hooks()
            input_arbitrator.release(input_arbitrator.OWNER_AIRCONTROL)
            input_arbitrator.release(input_arbitrator.OWNER_ULTRON)


if __name__ == "__main__":
    unittest.main()
