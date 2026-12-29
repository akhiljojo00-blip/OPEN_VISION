"""core/aircontrol2/adaptive_tracking.py — Frame hygiene, stall detection & tracking state.

Adapts frames from the existing core.hand_tracker.HandTracker (MediaPipe Tasks)
without duplicating webcam capture. Enforces monotonic timestamps, landmark
completeness, confidence gating, and automatic tracking-loss recovery.
"""
from __future__ import annotations

import math
from enum import Enum
from typing import Any, List, Optional, Sequence, Tuple

from core.aircontrol2.adaptive_filter import AdaptiveOneEuroFilter2D
from core.aircontrol2.models import Landmark3D, LandmarkFrame


class TrackingHealth(str, Enum):
    LOST = "lost"
    REACQUIRING = "reacquiring"
    HEALTHY = "healthy"
    STALLED = "stalled"
    LOW_CONFIDENCE = "low_confidence"


def adapt_mediapipe_landmarks(raw: Optional[Sequence[Any]]) -> Optional[Tuple[Landmark3D, ...]]:
    """Convert MediaPipe or core.hand_tracker.NormalizedLandmark sequence into immutable tuple."""
    if raw is None or len(raw) < 21:
        return None
    out: List[Landmark3D] = []
    for lm in raw[:21]:
        try:
            x = float(lm.x)
            y = float(lm.y)
            z = float(lm.z)
        except (AttributeError, TypeError, ValueError):
            return None
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            return None
        out.append(Landmark3D(x=x, y=y, z=z))
    return tuple(out)


class AdaptiveTracker:
    """Validates incoming landmark frames and tracks pointer/camera health."""

    def __init__(
        self,
        min_confidence: float = 0.50,
        stall_timeout_s: float = 0.75,
        reacquire_frames: int = 2,
        pointer_min_cutoff: float = 0.9,
        pointer_beta: float = 0.02,
    ) -> None:
        self.min_confidence = max(0.0, min(1.0, float(min_confidence)))
        self.stall_timeout_s = max(0.1, float(stall_timeout_s))
        self.reacquire_frames = max(1, int(reacquire_frames))

        self._pointer_filter = AdaptiveOneEuroFilter2D(
            min_cutoff=pointer_min_cutoff,
            beta=pointer_beta,
            deadzone=0.0015,
        )
        self._last_valid_ts: Optional[float] = None
        self._last_any_ts: Optional[float] = None
        self._consecutive_valid: int = 0
        self._health: TrackingHealth = TrackingHealth.LOST
        self._dropped_frames: int = 0
        self._tracking_losses: int = 0

    @property
    def health(self) -> TrackingHealth:
        return self._health

    @property
    def dropped_frames(self) -> int:
        return self._dropped_frames

    @property
    def tracking_losses(self) -> int:
        return self._tracking_losses

    def check_stall(self, now_s: float) -> bool:
        """Return True if no valid frame has arrived within stall_timeout_s."""
        if self._last_any_ts is None or not math.isfinite(now_s):
            return False
        if (now_s - self._last_any_ts) > self.stall_timeout_s:
            if self._health != TrackingHealth.STALLED:
                self._health = TrackingHealth.STALLED
                self._consecutive_valid = 0
                self._pointer_filter.reset()
                self._tracking_losses += 1
            return True
        return False

    def ingest(
        self,
        timestamp_s: float,
        image_landmarks: Optional[Sequence[Any]],
        world_landmarks: Optional[Sequence[Any]] = None,
        handedness: str = "Unknown",
        confidence: float = 1.0,
    ) -> Tuple[Optional[LandmarkFrame], Optional[Tuple[float, float]], TrackingHealth]:
        """Validate one frame, filter pointer position, and update health state."""
        if not math.isfinite(timestamp_s):
            self._dropped_frames += 1
            return None, None, self._health

        if self._last_any_ts is not None and timestamp_s <= self._last_any_ts:
            # Non-monotonic or duplicate timestamp: reject safely
            self._dropped_frames += 1
            return None, None, self._health

        self._last_any_ts = timestamp_s
        img_lms = adapt_mediapipe_landmarks(image_landmarks)
        if img_lms is None:
            if self._health in (TrackingHealth.HEALTHY, TrackingHealth.REACQUIRING):
                self._tracking_losses += 1
            self._health = TrackingHealth.LOST
            self._consecutive_valid = 0
            self._pointer_filter.reset()
            return None, None, self._health

        if not math.isfinite(confidence) or confidence < self.min_confidence:
            self._health = TrackingHealth.LOW_CONFIDENCE
            self._consecutive_valid = 0
            self._pointer_filter.reset()
            return None, None, self._health

        world_lms = adapt_mediapipe_landmarks(world_landmarks)
        frame = LandmarkFrame(
            timestamp_s=timestamp_s,
            image_landmarks=img_lms,
            world_landmarks=world_lms,
            handedness=str(handedness or "Unknown"),
            confidence=float(confidence),
        )

        self._consecutive_valid += 1
        self._last_valid_ts = timestamp_s
        if self._consecutive_valid < self.reacquire_frames:
            self._health = TrackingHealth.REACQUIRING
        else:
            self._health = TrackingHealth.HEALTHY

        # Pointer always comes from normalized image landmarks (index fingertip #8)
        idx_tip = img_lms[8]
        smooth_xy = self._pointer_filter.filter(idx_tip.x, idx_tip.y, timestamp_s)
        return frame, smooth_xy, self._health

    def reset(self) -> None:
        self._last_valid_ts = None
        self._last_any_ts = None
        self._consecutive_valid = 0
        self._health = TrackingHealth.LOST
        self._pointer_filter.reset()
