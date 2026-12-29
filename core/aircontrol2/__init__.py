"""core/aircontrol2 — Isolated VISION AirControl 2.0 adaptive gesture engine.

Runs strictly in SHADOW / TRAINING / PARKED mode for Milestone 1.
Does NOT replace core/gesture_*.py and does NOT execute physical mouse/keyboard actions.
"""
from __future__ import annotations

from typing import Any, List, Optional, Sequence, Tuple

from core.aircontrol2.adaptive_filter import AdaptiveOneEuroFilter1D, AdaptiveOneEuroFilter2D
from core.aircontrol2.adaptive_tracking import AdaptiveTracker, TrackingHealth
from core.aircontrol2.dynamic_gesture_recognizer import DynamicGestureRecognizer
from core.aircontrol2.gesture_command_mapper import GestureCommandMapper, default_command_catalog
from core.aircontrol2.gesture_conflict_detector import detect_conflicts
from core.aircontrol2.gesture_features import (
    FEATURE_DIM,
    classify_trajectory_direction,
    extract_static_features,
    feature_similarity,
    normalize_trajectory,
    trajectory_similarity,
)
from core.aircontrol2.gesture_profile_manager import GestureProfileManager
from core.aircontrol2.gesture_registry import GestureRegistry
from core.aircontrol2.gesture_safety import GestureSafetyController
from core.aircontrol2.gesture_trainer import GestureTrainer, TrainingSummary
from core.aircontrol2.models import (
    CollisionSeverity,
    CollisionWarning,
    CommandDispatchRecord,
    ExecutionMode,
    GestureDefinition,
    GestureKind,
    GestureProfile,
    GestureSample,
    GestureStage,
    Landmark3D,
    LandmarkFrame,
    RecognitionResult,
    RegisteredCommand,
)
from core.aircontrol2.mouse_interaction import (
    MouseActionEvent,
    MouseConfig,
    MouseInteractionEngine,
    MouseSink,
    MouseState,
    ShadowMouseSink,
)
from core.aircontrol2.static_gesture_recognizer import StaticGestureRecognizer

__version__ = "2.0.0-shadow"


class AirControl2Engine:
    """High-level coordinator uniting AirControl 2.0 modules in safe shadow mode."""

    def __init__(
        self,
        *,
        profile_manager: Optional[GestureProfileManager] = None,
        safety: Optional[GestureSafetyController] = None,
        mapper: Optional[GestureCommandMapper] = None,
    ) -> None:
        self.profile_manager = profile_manager or GestureProfileManager()
        self.registry = GestureRegistry(self.profile_manager.active_profile.gestures)
        self.tracker = AdaptiveTracker()
        self.static_recognizer = StaticGestureRecognizer()
        self.dynamic_recognizer = DynamicGestureRecognizer()
        self.mapper = mapper or GestureCommandMapper()
        self.safety = safety or GestureSafetyController()
        self.safety.set_mode(ExecutionMode.SHADOW)

    def shutdown(self) -> None:
        """Safely release inputs, clear buffers, and unregister safety hooks."""
        self.static_recognizer.reset()
        self.dynamic_recognizer.reset()
        self.tracker.reset()
        self.safety.release_all_inputs()
        self.safety.unregister_hooks()

    def switch_profile(self, profile_id: str) -> GestureProfile:
        prof = self.profile_manager.select_profile(profile_id)
        self.registry.replace_all(prof.gestures)
        self.static_recognizer.reset()
        self.dynamic_recognizer.reset()
        self.tracker.reset()
        return prof

    def process_frame(
        self,
        timestamp_s: float,
        image_landmarks: Optional[Sequence[Any]],
        world_landmarks: Optional[Sequence[Any]] = None,
        handedness: str = "Unknown",
        confidence: float = 1.0,
    ) -> Tuple[List[RecognitionResult], List[CommandDispatchRecord], TrackingHealth]:
        """Ingest one timestamped frame and emit shadow recognition + dispatch records."""
        frame, smooth_xy, health = self.tracker.ingest(
            timestamp_s=timestamp_s,
            image_landmarks=image_landmarks,
            world_landmarks=world_landmarks,
            handedness=handedness,
            confidence=confidence,
        )
        if frame is None:
            self.static_recognizer.reset()
            self.dynamic_recognizer.reset()
            self.safety.on_tracking_loss()
            return [], [], health

        allowed, reason = self.safety.can_authorize()
        gestures = self.registry.list_all(enabled_only=True)
        results: List[RecognitionResult] = []
        dispatches: List[CommandDispatchRecord] = []

        # 1. Static pose recognition
        static_res = self.static_recognizer.process(frame, gestures, allow_accept=allowed)
        if static_res is not None:
            static_res.cursor_xy = smooth_xy
            if static_res.stage == GestureStage.ACCEPTED:
                rec = self.mapper.authorize_and_simulate(
                    static_res, self.safety.mode, safety_allowed=allowed, safety_reason=reason
                )
                dispatches.append(rec)
            results.append(static_res)

        # 2. Dynamic movement recognition
        dyn_res = self.dynamic_recognizer.process(frame, gestures, allow_accept=allowed)
        if dyn_res is not None:
            dyn_res.cursor_xy = smooth_xy
            if dyn_res.stage == GestureStage.ACCEPTED:
                rec = self.mapper.authorize_and_simulate(
                    dyn_res, self.safety.mode, safety_allowed=allowed, safety_reason=reason
                )
                dispatches.append(rec)
            results.append(dyn_res)

        return results, dispatches, health


__all__ = [
    "__version__",
    "AdaptiveOneEuroFilter1D",
    "AdaptiveOneEuroFilter2D",
    "AdaptiveTracker",
    "AirControl2Engine",
    "CollisionSeverity",
    "CollisionWarning",
    "CommandDispatchRecord",
    "DynamicGestureRecognizer",
    "ExecutionMode",
    "FEATURE_DIM",
    "GestureCommandMapper",
    "GestureDefinition",
    "GestureKind",
    "GestureProfile",
    "GestureProfileManager",
    "GestureRegistry",
    "GestureSafetyController",
    "GestureSample",
    "GestureStage",
    "GestureTrainer",
    "Landmark3D",
    "LandmarkFrame",
    "MouseActionEvent",
    "MouseConfig",
    "MouseInteractionEngine",
    "MouseSink",
    "MouseState",
    "RecognitionResult",
    "RegisteredCommand",
    "ShadowMouseSink",
    "StaticGestureRecognizer",
    "TrackingHealth",
    "TrainingSummary",
    "classify_trajectory_direction",
    "default_command_catalog",
    "detect_conflicts",
    "extract_static_features",
    "feature_similarity",
    "normalize_trajectory",
    "trajectory_similarity",
]
