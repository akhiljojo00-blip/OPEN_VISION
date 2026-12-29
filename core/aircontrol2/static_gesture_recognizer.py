"""core/aircontrol2/static_gesture_recognizer.py — Template-based static pose recognizer.

Implements confidence-aware recognition with:
  - Scale- and orientation-normalized 24-dim hand features.
  - Hysteresis (lower release threshold than activation threshold).
  - Stable-frame count AND hold-duration gating.
  - Per-gesture cooldown & duplicate-trigger prevention.
  - Explicit lifecycle stage output (NONE -> DETECTED -> STABLE -> ACCEPTED -> SUPPRESSED).
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Tuple

from core.aircontrol2.gesture_features import extract_static_features, feature_similarity
from core.aircontrol2.models import (
    GestureDefinition,
    GestureKind,
    GestureStage,
    LandmarkFrame,
    RecognitionResult,
)


class StaticGestureRecognizer:
    """Matches incoming LandmarkFrames against registered static GestureDefinitions."""

    def __init__(self, hysteresis_margin: float = 0.08) -> None:
        self.hysteresis_margin = max(0.02, min(0.25, float(hysteresis_margin)))
        self._active_id: Optional[str] = None
        self._consecutive_frames: int = 0
        self._stable_since_s: Optional[float] = None
        self._accepted_for_hold: bool = False
        self._last_accepted_s: Dict[str, float] = {}
        self._last_ts_s: Optional[float] = None

    def reset(self) -> None:
        self._active_id = None
        self._consecutive_frames = 0
        self._stable_since_s = None
        self._accepted_for_hold = False

    def score_all(
        self,
        frame: LandmarkFrame,
        gestures: Iterable[GestureDefinition],
    ) -> List[Tuple[GestureDefinition, float]]:
        """Score every enabled static gesture with a trained template (descending)."""
        feats = extract_static_features(frame)
        scored: List[Tuple[GestureDefinition, float]] = []
        for g in gestures:
            if not g.enabled or g.kind != GestureKind.STATIC or not g.feature_mean:
                continue
            sim = feature_similarity(
                feats,
                g.feature_mean,
                std=g.feature_std,
                orientation_tolerance=g.orientation_tolerance,
            )
            # Sensitivity subtly shifts effective score around the decision boundary
            sens_adj = max(0.5, min(1.5, 0.85 + 0.15 * g.sensitivity))
            effective = max(0.0, min(1.0, sim * sens_adj))
            scored.append((g, effective))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored

    def process(
        self,
        frame: LandmarkFrame,
        gestures: Iterable[GestureDefinition],
        *,
        allow_accept: bool = True,
    ) -> Optional[RecognitionResult]:
        """Classify a single LandmarkFrame and return the leading RecognitionResult."""
        if not math.isfinite(frame.timestamp_s) or len(frame.image_landmarks) < 21:
            return None
        if self._last_ts_s is not None and frame.timestamp_s < self._last_ts_s:
            # Non-monotonic timestamp: ignore safely without corrupting hold/cooldown timers
            return None
        self._last_ts_s = frame.timestamp_s

        scored = self.score_all(frame, gestures)
        if not scored:
            self.reset()
            return None

        best_g, best_conf = scored[0]
        enter_thr = best_g.min_confidence
        release_thr = max(0.1, enter_thr - self.hysteresis_margin)

        # Hysteresis priority: if currently holding a gesture that stays above its release
        # threshold AND no competing gesture has cleared its enter threshold, keep holding
        # to avoid flicker between closely scored poses.
        if self._active_id is not None and self._active_id != best_g.gesture_id and best_conf < enter_thr:
            held_match = next(((g, c) for g, c in scored if g.gesture_id == self._active_id), None)
            if held_match is not None:
                hg, hc = held_match
                if hc >= max(0.1, hg.min_confidence - self.hysteresis_margin):
                    best_g, best_conf = hg, hc
                    enter_thr = hg.min_confidence
                    release_thr = max(0.1, enter_thr - self.hysteresis_margin)

        # Hysteresis: if already holding this gesture, use the lower release threshold
        if self._active_id == best_g.gesture_id:
            if best_conf < release_thr:
                self.reset()
                return None
        else:
            if best_conf < enter_thr:
                self.reset()
                return None
            # Switching to a different candidate gesture
            self._active_id = best_g.gesture_id
            self._consecutive_frames = 1
            self._stable_since_s = frame.timestamp_s
            self._accepted_for_hold = False
            return RecognitionResult(
                gesture_id=best_g.gesture_id,
                gesture_name=best_g.name,
                kind=GestureKind.STATIC,
                stage=GestureStage.DETECTED,
                confidence=best_conf,
                timestamp_s=frame.timestamp_s,
                command_id=best_g.command_id,
                executed=False,
                reason="Initial frame match above threshold",
            )

        self._consecutive_frames += 1
        held_ms = (frame.timestamp_s - (self._stable_since_s or frame.timestamp_s)) * 1000.0

        # Check stable-frame & hold-duration requirements
        if self._consecutive_frames < best_g.stable_frames or held_ms < best_g.hold_duration_ms:
            return RecognitionResult(
                gesture_id=best_g.gesture_id,
                gesture_name=best_g.name,
                kind=GestureKind.STATIC,
                stage=GestureStage.STABLE if self._consecutive_frames >= best_g.stable_frames else GestureStage.DETECTED,
                confidence=best_conf,
                timestamp_s=frame.timestamp_s,
                command_id=best_g.command_id,
                executed=False,
                reason=f"Holding ({self._consecutive_frames}/{best_g.stable_frames} frames, {held_ms:.0f}/{best_g.hold_duration_ms} ms)",
            )

        # Prevent duplicate triggers during one continuous hold
        if self._accepted_for_hold:
            return RecognitionResult(
                gesture_id=best_g.gesture_id,
                gesture_name=best_g.name,
                kind=GestureKind.STATIC,
                stage=GestureStage.STABLE,
                confidence=best_conf,
                timestamp_s=frame.timestamp_s,
                command_id=best_g.command_id,
                executed=False,
                reason="Already accepted for current hold (deduplicated)",
            )

        # Training / park / safety lock
        if not allow_accept:
            return RecognitionResult(
                gesture_id=best_g.gesture_id,
                gesture_name=best_g.name,
                kind=GestureKind.STATIC,
                stage=GestureStage.SUPPRESSED,
                confidence=best_conf,
                timestamp_s=frame.timestamp_s,
                command_id=best_g.command_id,
                executed=False,
                reason="Suppressed by current mode or safety gate",
            )

        # Cooldown gate
        last_t = self._last_accepted_s.get(best_g.gesture_id)
        if last_t is not None and (frame.timestamp_s - last_t) * 1000.0 < best_g.cooldown_ms:
            return RecognitionResult(
                gesture_id=best_g.gesture_id,
                gesture_name=best_g.name,
                kind=GestureKind.STATIC,
                stage=GestureStage.SUPPRESSED,
                confidence=best_conf,
                timestamp_s=frame.timestamp_s,
                command_id=best_g.command_id,
                executed=False,
                reason="Cooldown active",
            )

        self._last_accepted_s[best_g.gesture_id] = frame.timestamp_s
        self._accepted_for_hold = True
        return RecognitionResult(
            gesture_id=best_g.gesture_id,
            gesture_name=best_g.name,
            kind=GestureKind.STATIC,
            stage=GestureStage.ACCEPTED,
            confidence=best_conf,
            timestamp_s=frame.timestamp_s,
            command_id=best_g.command_id,
            executed=False,
            reason="Static pose stable and accepted",
        )
