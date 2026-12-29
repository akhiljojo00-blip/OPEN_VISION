"""tests/test_aircontrol2.py — Comprehensive automated tests for VISION AirControl 2.0.

All tests run strictly in SHADOW / TRAINING / PARKED mode with zero real desktop
mouse/keyboard execution and temporary directories for profile storage.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from typing import List

from core import input_arbitrator
from core.aircontrol2 import (
    AdaptiveOneEuroFilter1D,
    AdaptiveOneEuroFilter2D,
    AdaptiveTracker,
    AirControl2Engine,
    CollisionSeverity,
    ExecutionMode,
    GestureCommandMapper,
    GestureDefinition,
    GestureKind,
    GestureProfileManager,
    GestureRegistry,
    GestureSafetyController,
    GestureStage,
    GestureTrainer,
    Landmark3D,
    LandmarkFrame,
    StaticGestureRecognizer,
    TrackingHealth,
    classify_trajectory_direction,
    detect_conflicts,
    extract_static_features,
    feature_similarity,
)


def _rotate_3d(lm: Landmark3D, roll: float, pitch: float, yaw: float) -> Landmark3D:
    x, y, z = lm.x, lm.y, lm.z
    y1 = y * math.cos(pitch) - z * math.sin(pitch)
    z1 = y * math.sin(pitch) + z * math.cos(pitch)
    x2 = x * math.cos(yaw) + z1 * math.sin(yaw)
    z2 = -x * math.sin(yaw) + z1 * math.cos(yaw)
    x3 = x2 * math.cos(roll) - y1 * math.sin(roll)
    y3 = x2 * math.sin(roll) + y1 * math.cos(roll)
    return Landmark3D(x3, y3, z2)


def _make_pose_world(extended: tuple[bool, bool, bool, bool, bool]) -> List[Landmark3D]:
    """Build anatomically structured metric 3D hand pose (thumb, idx, mid, ring, pinky)."""
    th, ix, md, rg, pk = extended
    lms = [Landmark3D(0.0, 0.0, 0.0)] * 21
    lms[0] = Landmark3D(0.0, 0.0, 0.0)
    lms[5] = Landmark3D(0.035, -0.095, 0.0)
    lms[9] = Landmark3D(0.010, -0.100, 0.0)
    lms[13] = Landmark3D(-0.015, -0.095, 0.0)
    lms[17] = Landmark3D(-0.035, -0.085, 0.0)

    # Thumb
    lms[1] = Landmark3D(0.025, -0.035, 0.0)
    lms[2] = Landmark3D(0.045, -0.065, 0.0)
    if th:
        lms[3] = Landmark3D(0.065, -0.095, 0.0)
        lms[4] = Landmark3D(0.085, -0.125, 0.0)
    else:
        lms[3] = Landmark3D(0.035, -0.080, 0.02)
        lms[4] = Landmark3D(0.015, -0.075, 0.03)

    def _finger(base_idx: int, x: float, mcp_y: float, is_ext: bool, length: float) -> None:
        lms[base_idx] = Landmark3D(x, mcp_y, 0.0)
        if is_ext:
            lms[base_idx + 1] = Landmark3D(x, mcp_y - length * 0.4, 0.0)
            lms[base_idx + 2] = Landmark3D(x, mcp_y - length * 0.72, 0.0)
            lms[base_idx + 3] = Landmark3D(x, mcp_y - length, 0.0)
        else:
            lms[base_idx + 1] = Landmark3D(x, mcp_y - length * 0.25, 0.02)
            lms[base_idx + 2] = Landmark3D(x, mcp_y - length * 0.10, 0.038)
            lms[base_idx + 3] = Landmark3D(x, mcp_y + length * 0.08, 0.025)

    _finger(5, 0.035, -0.095, ix, 0.080)
    _finger(9, 0.010, -0.100, md, 0.088)
    _finger(13, -0.015, -0.095, rg, 0.080)
    _finger(17, -0.035, -0.085, pk, 0.065)
    return lms


def _world_to_image(world: List[Landmark3D], tx: float = 0.5, ty: float = 0.65) -> List[Landmark3D]:
    return [Landmark3D(tx + lm.x * 2.2, ty + lm.y * 2.2, lm.z * 2.0) for lm in world]


def _make_frame(ts: float, extended: tuple[bool, bool, bool, bool, bool], *, tx: float = 0.5, ty: float = 0.65, conf: float = 0.95, rot: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> LandmarkFrame:
    w = _make_pose_world(extended)
    if rot != (0.0, 0.0, 0.0):
        w = [_rotate_3d(lm, *rot) for lm in w]
    img = _world_to_image(w, tx=tx, ty=ty)
    return LandmarkFrame(timestamp_s=ts, image_landmarks=tuple(img), world_landmarks=tuple(w), handedness="Right", confidence=conf)


class TestAdaptiveFilter(unittest.TestCase):
    def test_rejects_malformed_and_non_monotonic_timestamps(self):
        f = AdaptiveOneEuroFilter1D()
        self.assertAlmostEqual(f.filter(0.5, 1.0), 0.5)
        self.assertAlmostEqual(f.filter(0.9, 1.0), 0.5)       # duplicate ts
        self.assertAlmostEqual(f.filter(0.9, 0.5), 0.5)       # backwards ts
        self.assertAlmostEqual(f.filter(float("nan"), 1.1), 0.5)
        self.assertAlmostEqual(f.filter(0.9, float("inf")), 0.5)

    def test_stale_timestamp_resets_without_lag(self):
        f = AdaptiveOneEuroFilter1D(stale_reset_s=0.4)
        self.assertAlmostEqual(f.filter(0.1, 1.0), 0.1)
        self.assertAlmostEqual(f.filter(0.9, 2.0), 0.9)  # gap > 0.4s snaps cleanly

    def test_smooths_jitter_and_tracks_step(self):
        f = AdaptiveOneEuroFilter2D(min_cutoff=0.8, beta=0.05, deadzone=0.0)
        outs = [f.filter(0.5 + (0.008 if i % 2 else -0.008), 0.5, i * 0.033) for i in range(20)]
        raw_var = sum((0.008 if i % 2 else -0.008) ** 2 for i in range(20)) / 20
        flt_var = sum((x - 0.5) ** 2 for x, _ in outs[5:]) / len(outs[5:])
        self.assertLess(flt_var, raw_var * 0.4)
        # Rapid step should move decisively toward target
        for k in range(10):
            x, _ = f.filter(0.9, 0.5, 1.0 + k * 0.033)
        self.assertGreater(x, 0.80)


class TestAdaptiveTracking(unittest.TestCase):
    def test_loss_low_conf_stall_and_reacquire(self):
        t = AdaptiveTracker(min_confidence=0.6, stall_timeout_s=0.5, reacquire_frames=2)
        fr = _make_frame(1.0, (False, True, False, False, False))
        f1, p1, h1 = t.ingest(1.0, fr.image_landmarks, fr.world_landmarks, "Right", 0.95)
        self.assertIsNotNone(f1)
        self.assertEqual(h1, TrackingHealth.REACQUIRING)
        f2, p2, h2 = t.ingest(1.033, fr.image_landmarks, fr.world_landmarks, "Right", 0.95)
        self.assertEqual(h2, TrackingHealth.HEALTHY)
        # Non-monotonic drop
        f_bad, _, _ = t.ingest(1.033, fr.image_landmarks, fr.world_landmarks, "Right", 0.95)
        self.assertIsNone(f_bad)
        self.assertEqual(t.dropped_frames, 1)
        # Low confidence
        f_low, _, h_low = t.ingest(1.066, fr.image_landmarks, fr.world_landmarks, "Right", 0.2)
        self.assertIsNone(f_low)
        self.assertEqual(h_low, TrackingHealth.LOW_CONFIDENCE)
        # Tracking loss
        f_lost, _, h_lost = t.ingest(1.10, None)
        self.assertIsNone(f_lost)
        self.assertEqual(h_lost, TrackingHealth.LOST)
        # Stall detection
        self.assertTrue(t.check_stall(2.0))
        self.assertEqual(t.health, TrackingHealth.STALLED)


class TestStaticTrainingAndRecognition(unittest.TestCase):
    def test_3d_rotation_invariance_of_features(self):
        base = extract_static_features(_make_frame(1.0, (False, True, True, False, False)))
        rot = extract_static_features(_make_frame(1.0, (False, True, True, False, False), rot=(0.5, -0.4, 0.6)))
        self.assertGreater(feature_similarity(base, rot), 0.98)

    def test_train_peace_vs_thumbs_up_and_lifecycle_stages(self):
        # Train Peace (index + middle)
        tr_peace = GestureTrainer(GestureKind.STATIC, min_samples=3)
        for i in range(4):
            tr_peace.add_static_sample(_make_frame(i * 0.1, (False, True, True, False, False)))
        peace = GestureDefinition("peace", "Peace Sign", "Take screenshot", GestureKind.STATIC, command_id="screenshot", hold_duration_ms=60, stable_frames=3, cooldown_ms=500)
        summary = tr_peace.train(peace)
        self.assertTrue(summary.ok)
        self.assertGreater(summary.validation_score, 0.95)

        # Train Thumbs Up (thumb only)
        tr_tu = GestureTrainer(GestureKind.STATIC, min_samples=3)
        for i in range(4):
            tr_tu.add_static_sample(_make_frame(i * 0.1, (True, False, False, False, False)))
        thumbs = GestureDefinition("thumbs_up", "Thumbs Up", "Open browser", GestureKind.STATIC, command_id="open_browser", hold_duration_ms=60, stable_frames=3, cooldown_ms=500)
        self.assertTrue(tr_tu.train(thumbs).ok)

        # No conflict between distinct poses
        self.assertEqual(len(detect_conflicts(thumbs, [peace])), 0)

        # Lifecycle check: DETECTED -> STABLE -> ACCEPTED -> deduplicated
        rec = StaticGestureRecognizer()
        r1 = rec.process(_make_frame(1.00, (False, True, True, False, False)), [peace, thumbs])
        self.assertEqual(r1.stage, GestureStage.DETECTED)
        r2 = rec.process(_make_frame(1.03, (False, True, True, False, False)), [peace, thumbs])
        self.assertEqual(r2.stage, GestureStage.DETECTED)
        r3 = rec.process(_make_frame(1.07, (False, True, True, False, False)), [peace, thumbs])
        self.assertEqual(r3.stage, GestureStage.ACCEPTED)
        self.assertEqual(r3.gesture_id, "peace")
        r4 = rec.process(_make_frame(1.10, (False, True, True, False, False)), [peace, thumbs])
        self.assertEqual(r4.stage, GestureStage.STABLE)  # deduplicated during hold

        # Release then re-trigger inside cooldown -> SUPPRESSED
        self.assertIsNone(rec.process(_make_frame(1.15, (False, False, False, False, False)), [peace, thumbs]))
        rec.process(_make_frame(1.20, (False, True, True, False, False)), [peace, thumbs])
        rec.process(_make_frame(1.23, (False, True, True, False, False)), [peace, thumbs])
        r_cd = rec.process(_make_frame(1.27, (False, True, True, False, False)), [peace, thumbs])
        self.assertEqual(r_cd.stage, GestureStage.SUPPRESSED)


class TestDynamicAndConflictDetection(unittest.TestCase):
    def _sweep_frames(self, fn, n: int = 16, dt: float = 0.04) -> List[LandmarkFrame]:
        out = []
        for i in range(n):
            tx, ty = fn(i / max(1, n - 1))
            out.append(_make_frame(1.0 + i * dt, (False, True, False, False, False), tx=tx, ty=ty))
        return out

    def test_wave_circle_and_swipe_classification(self):
        wave_pts = [[0.5 + 0.15 * math.sin(2 * math.pi * 1.5 * (i / 20)), 0.5, 0.0] for i in range(21)]
        self.assertEqual(classify_trajectory_direction(wave_pts), "wave")
        circle_pts = [[0.5 + 0.12 * math.cos(2 * math.pi * i / 20), 0.5 + 0.12 * math.sin(2 * math.pi * i / 20), 0.0] for i in range(21)]
        self.assertEqual(classify_trajectory_direction(circle_pts), "circle_cw")
        right_pts = [[0.2 + 0.5 * (i / 15), 0.5, 0.0] for i in range(16)]
        self.assertEqual(classify_trajectory_direction(right_pts), "swipe_right")

    def test_dynamic_engine_shadow_authorization(self):
        engine = AirControl2Engine()
        # Explicitly opt-in command mapping (default built-ins are observe-only `none`)
        g = engine.registry.get("builtin_swipe_right")
        g.command_id = "shortcut_tab_next"
        engine.registry.save(g)
        frames = self._sweep_frames(lambda u: (0.2 + 0.55 * u, 0.5))
        dispatches = []
        for fr in frames:
            _, ds, _ = engine.process_frame(fr.timestamp_s, fr.image_landmarks, fr.world_landmarks, "Right", 0.95)
            dispatches.extend(ds)
        self.assertTrue(any(d.authorized and not d.executed and d.stage == GestureStage.AUTHORIZED for d in dispatches))

    def test_conflict_gate_blocks_duplicate_static_pose(self):
        reg = GestureRegistry()
        tr = GestureTrainer(GestureKind.STATIC, min_samples=2)
        for i in range(3):
            tr.add_static_sample(_make_frame(i * 0.1, (False, True, True, False, False)))
        g1 = GestureDefinition("g1", "Peace A", "", GestureKind.STATIC)
        tr.train(g1)
        ok, _, _ = reg.save(g1)
        self.assertTrue(ok)

        g2 = GestureDefinition("g2", "Peace B", "", GestureKind.STATIC)
        tr.train(g2)
        ok2, warns, _ = reg.save(g2, acknowledge_conflicts=False)
        self.assertFalse(ok2)
        self.assertTrue(any(w.severity in (CollisionSeverity.HIGH, CollisionSeverity.CRITICAL) for w in warns))

        ok3, _, _ = reg.save(g2, acknowledge_conflicts=True)
        self.assertTrue(ok3)


class TestSafetyCommandMapperAndProfiles(unittest.TestCase):
    def test_command_mapper_security_and_training_lockout(self):
        mapper = GestureCommandMapper()
        self.assertFalse(mapper.register_url_command("bad_file", "Evil", "file:///C:/Windows/cmd.exe"))
        self.assertFalse(mapper.register_url_command("bad_js", "XSS", "javascript:alert(1)"))
        self.assertTrue(mapper.register_url_command("docs", "Docs", "https://example.com"))

        engine = AirControl2Engine(mapper=mapper)
        engine.safety.set_mode(ExecutionMode.TRAINING)
        allowed, reason = engine.safety.can_authorize()
        self.assertFalse(allowed)
        self.assertIn("Training", reason)

    def test_input_arbitrator_preemption_and_emergency_stop(self):
        released = {"mouse": 0, "mods": 0}
        safety = GestureSafetyController(
            hook_name=input_arbitrator.OWNER_AIRCONTROL,
            release_mouse_cb=lambda: released.__setitem__("mouse", released["mouse"] + 1),
            release_modifiers_cb=lambda: released.__setitem__("mods", released["mods"] + 1),
        )
        safety.register_hooks()
        try:
            input_arbitrator.acquire(input_arbitrator.OWNER_AIRCONTROL)
            safety.track_held_button("left")
            safety.track_held_modifier("ctrl")
            # ULTRON preempts AirControl
            self.assertTrue(input_arbitrator.acquire(input_arbitrator.OWNER_ULTRON, allow_preempt=True))
            self.assertEqual(safety.mode, ExecutionMode.PARKED)
            self.assertGreaterEqual(released["mouse"], 1)
            self.assertGreaterEqual(released["mods"], 1)
            input_arbitrator.release(input_arbitrator.OWNER_ULTRON)

            safety.clear_emergency_stop(ExecutionMode.SHADOW)
            input_arbitrator.trigger_emergency_stop("unit test")
            self.assertTrue(safety.is_emergency_stopped)
            self.assertEqual(safety.mode, ExecutionMode.PARKED)
        finally:
            safety.unregister_hooks()
            input_arbitrator.release(input_arbitrator.OWNER_AIRCONTROL)
            input_arbitrator.release(input_arbitrator.OWNER_ULTRON)

    def test_profile_export_import_validation(self):
        with tempfile.TemporaryDirectory() as td:
            pm = GestureProfileManager(storage_dir=Path(td))
            out = pm.export_profile("default", Path(td) / "def.json")
            self.assertTrue(out.exists())
            reloaded = pm.import_profile(out, overwrite=True)
            self.assertEqual(reloaded.profile_id, "default")
            self.assertEqual(reloaded.schema_version, "2.0")

            bad = Path(td) / "bad.json"
            bad.write_text(json.dumps({"schema_version": "9.9", "profile_id": "x"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                pm.import_profile(bad)

    def test_gesture_studio_headless_qt_smoke(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from gui.gesture_studio import GestureStudioWidget

        app = QApplication.instance() or QApplication([])
        w = GestureStudioWidget()
        w.show()
        w._on_new_gesture()
        w._name_edit.setText("Peace Screenshot")
        w._on_check_conflicts()
        w._on_emergency_stop()
        self.assertTrue(w.engine.safety.is_emergency_stopped)
        w.update_preview("Peace Sign", GestureStage.AUTHORIZED, 0.92, "Shadow authorized only")
        w.close()
        app.processEvents()


class TestMilestone11HardeningRegressions(unittest.TestCase):
    """Targeted regression tests for every Milestone 1.1 audit finding."""

    def test_profile_and_model_reject_malformed_and_traversal(self):
        from core.aircontrol2.models import GestureProfile
        # Path traversal in profile_id
        with self.assertRaises(ValueError):
            GestureProfile.from_dict({"schema_version": "2.0", "profile_id": "../../evil", "gestures": {}})
        # NaN in sensitivity
        with self.assertRaises(ValueError):
            GestureDefinition.from_dict({"gesture_id": "g1", "name": "Bad", "kind": "static", "sensitivity": float("nan")})
        # Boolean disguised as int
        with self.assertRaises(ValueError):
            GestureDefinition.from_dict({"gesture_id": "g1", "name": "Bad", "kind": "static", "cooldown_ms": True})
        # Wrong feature vector dimension
        with self.assertRaises(ValueError):
            GestureDefinition.from_dict({"gesture_id": "g1", "name": "Bad", "kind": "static", "feature_mean": [0.1, 0.2]})
        # Non-finite trajectory coordinate
        with self.assertRaises(ValueError):
            GestureDefinition.from_dict({"gesture_id": "g1", "name": "Bad", "kind": "dynamic", "trajectory_template": [[0.0, float("inf")], [1.0, 1.0]]})
        # Oversized trajectory (>128 points)
        with self.assertRaises(ValueError):
            GestureDefinition.from_dict({"gesture_id": "g1", "name": "Bad", "kind": "dynamic", "trajectory_template": [[0.0, 0.0]] * 129})
        # Key / gesture_id mismatch
        with self.assertRaises(ValueError):
            GestureProfile.from_dict({"schema_version": "2.0", "profile_id": "ok", "gestures": {"a": {"gesture_id": "b", "name": "Mismatch", "kind": "static"}}})

    def test_registry_rejects_invalid_and_does_not_mutate_caller(self):
        reg = GestureRegistry()
        bad = GestureDefinition("bad_id", "Bad", "", GestureKind.STATIC, feature_mean=[0.1, 0.2])
        ok, _, msg = reg.save(bad)
        self.assertFalse(ok)
        self.assertIn("Invalid gesture template", msg)
        self.assertIsNone(reg.get("bad_id"))

        # Caller object mutation check on conflict acknowledgement
        tr = GestureTrainer(GestureKind.STATIC, min_samples=2)
        for i in range(3):
            tr.add_static_sample(_make_frame(i * 0.1, (False, True, True, False, False)))
        g1 = GestureDefinition("g1", "Peace A", "", GestureKind.STATIC)
        tr.train(g1)
        reg.save(g1)
        g2 = GestureDefinition("g2", "Peace B", "", GestureKind.STATIC)
        tr.train(g2)
        orig_ack = list(g2.acknowledged_conflicts)
        ok2, _, _ = reg.save(g2, acknowledge_conflicts=True)
        self.assertTrue(ok2)
        self.assertEqual(g2.acknowledged_conflicts, orig_ack)  # caller list NOT mutated

    def test_loo_validation_no_leakage_and_held_out_generalization(self):
        # Train on 5 upright samples
        tr = GestureTrainer(GestureKind.STATIC, min_samples=3)
        for i in range(5):
            tr.add_static_sample(_make_frame(i * 0.05, (False, True, True, False, False)))
        peace = GestureDefinition("peace", "Peace", "", GestureKind.STATIC, hold_duration_ms=0, stable_frames=1, min_confidence=0.75)
        summary = tr.train(peace)
        self.assertTrue(summary.ok)
        self.assertGreater(summary.validation_score, 0.90)

        # Evaluate on UNSEEN rotated held-out samples (not in training set)
        rec = StaticGestureRecognizer()
        hits = 0
        held_out = [
            _make_frame(2.0 + i * 0.1, (False, True, True, False, False), rot=(0.35 * (i - 2), -0.25 * (i - 2), 0.4 * (i - 2)))
            for i in range(5)
        ]
        for fr in held_out:
            rec.reset()
            res = rec.process(fr, [peace])
            if res is not None and res.gesture_id == "peace" and res.confidence >= peace.min_confidence:
                hits += 1
        self.assertEqual(hits, 5)

    def test_command_reassignment_preserves_template(self):
        reg = GestureRegistry()
        tr = GestureTrainer(GestureKind.STATIC, min_samples=2)
        for i in range(3):
            tr.add_static_sample(_make_frame(i * 0.1, (True, False, False, False, False)))
        g = GestureDefinition("thumbs", "Thumbs Up", "", GestureKind.STATIC, command_id="open_browser")
        tr.train(g)
        saved_mean = list(g.feature_mean)
        reg.save(g)
        # Reassign command without retraining
        g_edit = reg.get("thumbs")
        g_edit.command_id = "volume_up"
        ok, _, _ = reg.save(g_edit)
        self.assertTrue(ok)
        reloaded = reg.get("thumbs")
        self.assertEqual(reloaded.command_id, "volume_up")
        self.assertEqual(reloaded.feature_mean, saved_mean)

    def test_set_mode_cannot_bypass_emergency_stop(self):
        safety = GestureSafetyController(hook_name="test_estop_lock")
        safety.trigger_emergency_stop()
        self.assertTrue(safety.is_emergency_stopped)
        safety.set_mode(ExecutionMode.SHADOW)
        self.assertTrue(safety.is_emergency_stopped)
        self.assertEqual(safety.mode, ExecutionMode.PARKED)
        allowed, _ = safety.can_authorize()
        self.assertFalse(allowed)
        # Explicit clear restores shadow mode
        safety.clear_emergency_stop(ExecutionMode.SHADOW)
        self.assertFalse(safety.is_emergency_stopped)
        self.assertEqual(safety.mode, ExecutionMode.SHADOW)

    def test_url_and_mode_dispatch_boundaries(self):
        mapper = GestureCommandMapper()
        for bad_url in (
            "https://example.com\r\nInjected: 1",
            "https://user:pass@example.com/",
            "http://example.com:99999/",
            "https://example.com/with space",
            "file:///etc/passwd",
        ):
            self.assertFalse(mapper.register_url_command("u_bad", "Bad", bad_url), bad_url)

        from core.aircontrol2.models import RecognitionResult
        res = RecognitionResult("g1", "Test", GestureKind.STATIC, GestureStage.ACCEPTED, 0.9, 1.0, command_id="screenshot")
        rec = mapper.authorize_and_simulate(res, "live")  # invalid forged mode string
        self.assertFalse(rec.authorized)
        self.assertFalse(rec.executed)
        self.assertEqual(rec.stage, GestureStage.SUPPRESSED)

        # Sensitive command requires explicit confirmation callback returning True
        res_lock = RecognitionResult("g2", "Lock", GestureKind.STATIC, GestureStage.ACCEPTED, 0.95, 2.0, command_id="vision_lock_screen")
        rec_denied = mapper.authorize_and_simulate(res_lock, ExecutionMode.SHADOW, safety_allowed=True)
        self.assertFalse(rec_denied.authorized)
        self.assertTrue(rec_denied.requires_confirmation)
        self.assertFalse(rec_denied.executed)

    def test_static_and_dynamic_non_monotonic_and_malformed_frames(self):
        rec = StaticGestureRecognizer()
        tr = GestureTrainer(GestureKind.STATIC, min_samples=2)
        for i in range(3):
            tr.add_static_sample(_make_frame(i * 0.1, (False, True, True, False, False)))
        peace = GestureDefinition("peace", "Peace", "", GestureKind.STATIC, hold_duration_ms=0, stable_frames=1)
        tr.train(peace)
        self.assertIsNotNone(rec.process(_make_frame(2.0, (False, True, True, False, False)), [peace]))
        # Backwards timestamp safely ignored
        self.assertIsNone(rec.process(_make_frame(1.0, (False, True, True, False, False)), [peace]))
        # NaN timestamp safely ignored
        self.assertIsNone(rec.process(_make_frame(float("nan"), (False, True, True, False, False)), [peace]))

        from core.aircontrol2 import DynamicGestureRecognizer
        drec = DynamicGestureRecognizer()
        short_fr = LandmarkFrame(1.0, (Landmark3D(0.0, 0.0, 0.0),) * 5)
        self.assertIsNone(drec.process(short_fr, []))

    def test_incomplete_arc_not_classified_as_swipe(self):
        # 120-degree circular arc should NOT trigger a swipe
        pts = [[0.5 + 0.15 * math.cos(a), 0.5 + 0.15 * math.sin(a), 0.0] for a in [i * (2 * math.pi / 3) / 10 for i in range(11)]]
        self.assertNotIn("swipe", classify_trajectory_direction(pts))

    def test_registry_concurrent_crud_thread_safety(self):
        import threading
        reg = GestureRegistry()
        errors = []

        def worker(tid: int):
            try:
                for i in range(25):
                    gid = f"g_{tid}_{i}"
                    g = GestureDefinition(gid, f"G {gid}", "", GestureKind.STATIC)
                    reg.save(g)
                    _ = reg.list_all()
                    reg.set_enabled(gid, False)
                    reg.delete(gid)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(k,)) for k in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)
        self.assertEqual(errors, [])

    def test_studio_train_does_not_bypass_conflict_gate_and_syncs_kind(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from gui.gesture_studio import GestureStudioWidget

        app = QApplication.instance() or QApplication([])
        w = GestureStudioWidget()
        # Switching kind syncs trainer kind
        w._kind_combo.setCurrentIndex(w._kind_combo.findData(GestureKind.DYNAMIC.value))
        self.assertEqual(w.trainer.kind, GestureKind.DYNAMIC)
        w._kind_combo.setCurrentIndex(w._kind_combo.findData(GestureKind.STATIC.value))
        self.assertEqual(w.trainer.kind, GestureKind.STATIC)

        # Save existing Peace A
        for i in range(3):
            w.trainer.add_static_sample(_make_frame(i * 0.1, (False, True, True, False, False)))
        w._selected_id = "peace_a"
        w._name_edit.setText("Peace A")
        w._on_train()
        self.assertIsNotNone(w.engine.registry.get("peace_a"))

        # Attempt to train duplicate Peace B WITHOUT acknowledging conflict -> MUST BE BLOCKED
        w._selected_id = "peace_b"
        w._name_edit.setText("Peace B")
        w._ack_chk.setChecked(False)
        w.trainer = GestureTrainer(kind=GestureKind.STATIC)
        for i in range(3):
            w.trainer.add_static_sample(_make_frame(i * 0.1, (False, True, True, False, False)))
        w._on_train()
        self.assertIsNone(w.engine.registry.get("peace_b"))

        # Explicit shutdown on close
        w.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
