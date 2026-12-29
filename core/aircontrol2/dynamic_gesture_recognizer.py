"""core/aircontrol2/dynamic_gesture_recognizer.py — Timestamped trajectory gesture recognizer.

Tracks a sliding window of index-fingertip / palm positions with monotonic timestamps,
normalizes translation/scale/length, and recognizes:
  - Custom recorded dynamic gesture templates (trajectory similarity).
  - Built-in directional & motion hints (swipe_left, swipe_right, swipe_up, swipe_down,
    circle_cw, circle_ccw, wave).
"""
from __future__ import annotations

import math
from collections import deque
from typing import Deque, Dict, Iterable, List, Optional, Tuple

from core.aircontrol2.gesture_features import (
    classify_trajectory_direction,
    normalize_trajectory,
    trajectory_similarity,
)
from core.aircontrol2.models import (
    GestureDefinition,
    GestureKind,
    GestureStage,
    LandmarkFrame,
    RecognitionResult,
)


class DynamicGestureRecognizer:
    """Sliding-window recognizer for timestamped dynamic hand movements."""

    def __init__(
        self,
        window_duration_s: float = 1.2,
        min_points: int = 8,
        min_duration_s: float = 0.22,
        resample_len: int = 32,
        track_landmark: int = 8,  # Index fingertip by default
    ) -> None:
        self.window_duration_s = max(0.3, min(4.0, float(window_duration_s)))
        self.min_points = max(4, int(min_points))
        self.min_duration_s = max(0.08, float(min_duration_s))
        self.resample_len = max(12, int(resample_len))
        self.track_landmark = track_landmark
        self._buffer: Deque[Tuple[float, List[float]]] = deque(maxlen=180)
        self._last_accepted_s: Dict[str, float] = {}
        self._last_motion_ts: Optional[float] = None

    def reset(self) -> None:
        self._buffer.clear()
        self._last_motion_ts = None

    def _prune(self, now_s: float) -> None:
        cutoff = now_s - self.window_duration_s
        while self._buffer and self._buffer[0][0] < cutoff:
            self._buffer.popleft()

    def current_trajectory(self) -> List[List[float]]:
        return [pt for _, pt in self._buffer]

    def process(
        self,
        frame: LandmarkFrame,
        gestures: Iterable[GestureDefinition],
        *,
        allow_accept: bool = True,
    ) -> Optional[RecognitionResult]:
        """Append frame to sliding window and check for matching dynamic gestures."""
        if not math.isfinite(frame.timestamp_s) or len(frame.image_landmarks) < 21:
            return None
        if self._last_motion_ts is not None and frame.timestamp_s <= self._last_motion_ts:
            return None
        self._last_motion_ts = frame.timestamp_s

        lm = frame.image_landmarks[self.track_landmark]
        self._buffer.append((frame.timestamp_s, [lm.x, lm.y, lm.z]))
        self._prune(frame.timestamp_s)

        if len(self._buffer) < self.min_points:
            return None

        duration_s = self._buffer[-1][0] - self._buffer[0][0]
        if duration_s < self.min_duration_s:
            return None

        raw_pts = [pt for _, pt in self._buffer]
        direction = classify_trajectory_direction(raw_pts)
        if direction == "stationary":
            return None

        norm_pts = normalize_trajectory(raw_pts, target_len=self.resample_len)
        best: Optional[Tuple[GestureDefinition, float]] = None

        for g in gestures:
            if not g.enabled or g.kind != GestureKind.DYNAMIC:
                continue
            conf = 0.0
            if g.trajectory_template:
                tmpl = normalize_trajectory(g.trajectory_template, target_len=self.resample_len)
                conf = trajectory_similarity(norm_pts, tmpl)
                # Boost slightly if coarse direction matches hint
                if g.direction_hint and g.direction_hint == direction:
                    conf = min(1.0, conf + 0.06)
            elif g.direction_hint and g.direction_hint == direction:
                conf = 0.85

            sens_adj = max(0.5, min(1.5, 0.88 + 0.12 * g.sensitivity))
            conf = max(0.0, min(1.0, conf * sens_adj))
            if conf >= g.min_confidence and (best is None or conf > best[1]):
                best = (g, conf)

        if best is None:
            return None

        g, conf = best
        if not allow_accept:
            return RecognitionResult(
                gesture_id=g.gesture_id,
                gesture_name=g.name,
                kind=GestureKind.DYNAMIC,
                stage=GestureStage.SUPPRESSED,
                confidence=conf,
                timestamp_s=frame.timestamp_s,
                command_id=g.command_id,
                executed=False,
                reason="Suppressed by current mode or safety gate",
            )

        last_t = self._last_accepted_s.get(g.gesture_id)
        if last_t is not None and (frame.timestamp_s - last_t) * 1000.0 < g.cooldown_ms:
            return RecognitionResult(
                gesture_id=g.gesture_id,
                gesture_name=g.name,
                kind=GestureKind.DYNAMIC,
                stage=GestureStage.SUPPRESSED,
                confidence=conf,
                timestamp_s=frame.timestamp_s,
                command_id=g.command_id,
                executed=False,
                reason="Dynamic gesture cooldown active",
            )

        self._last_accepted_s[g.gesture_id] = frame.timestamp_s
        # Clear window after accepting to prevent immediate re-trigger on tail of motion
        self._buffer.clear()
        return RecognitionResult(
            gesture_id=g.gesture_id,
            gesture_name=g.name,
            kind=GestureKind.DYNAMIC,
            stage=GestureStage.ACCEPTED,
            confidence=conf,
            timestamp_s=frame.timestamp_s,
            command_id=g.command_id,
            executed=False,
            reason=f"Dynamic pattern '{direction}' accepted",
        )
