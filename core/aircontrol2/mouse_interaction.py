"""core/aircontrol2/mouse_interaction.py — Mouse-first deterministic hand interaction engine.

Primary product goal: control Windows like a normal mouse using natural hand gestures.
  - Index only extended       -> CURSOR_MOVE (adaptive One Euro smoothing, calibrated mapping)
  - Thumb + Index short pinch -> LEFT_CLICK (single click, hysteresis, release required)
  - Thumb + Index held pinch  -> LEFT_DRAG (mouse down once, move while held, release on open)
  - Index + Middle extended   -> SCROLL (relative Y movement, deadzone, freezes cursor)
  - Thumb + Middle pinch      -> RIGHT_CLICK (configurable, disambiguated, single click)
  - Tracking loss / stall     -> TRACKING_LOST (releases held buttons, stable reacquisition)
  - Emergency stop            -> EMERGENCY_STOP (overrides every state, releases all inputs)

Safety default:
  Uses `ShadowMouseSink` by default — NO physical desktop mouse/keyboard calls occur unless
  a caller explicitly supplies a live sink after manual hardware validation and approval.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Protocol, Tuple

from core.aircontrol2.adaptive_filter import AdaptiveOneEuroFilter2D
from core.aircontrol2.adaptive_tracking import AdaptiveTracker, TrackingHealth
from core.aircontrol2.gesture_features import _cos_angle, _dist, palm_scale
from core.aircontrol2.gesture_safety import GestureSafetyController
from core.aircontrol2.models import ExecutionMode, Landmark3D, LandmarkFrame


class MouseState(str, Enum):
    PARKED = "parked"
    CURSOR_MOVE = "cursor_move"
    LEFT_CLICK = "left_click"
    LEFT_DRAG = "left_drag"
    SCROLL = "scroll"
    RIGHT_CLICK = "right_click"
    TRACKING_LOST = "tracking_lost"
    EMERGENCY_STOP = "emergency_stop"


@dataclass(frozen=True)
class MouseActionEvent:
    """Single emitted mouse interaction event."""
    kind: str  # "move" | "click" | "mouse_down" | "mouse_up" | "scroll"
    x: int = 0
    y: int = 0
    button: str = "left"
    scroll_delta: int = 0
    timestamp_s: float = 0.0
    state: MouseState = MouseState.PARKED
    executed_physically: bool = False


class MouseSink(Protocol):
    """Abstract destination for mouse events (shadow simulation by default)."""
    def emit(self, event: MouseActionEvent) -> None: ...
    def release_all(self) -> None: ...


class ShadowMouseSink:
    """Safe in-memory simulation sink — NEVER touches the real Windows cursor or buttons."""

    def __init__(self) -> None:
        self.events: List[MouseActionEvent] = []
        self.held_buttons: set[str] = set()
        self.release_all_calls: int = 0

    def emit(self, event: MouseActionEvent) -> None:
        if event.kind == "mouse_down":
            self.held_buttons.add(event.button)
        elif event.kind == "mouse_up":
            self.held_buttons.discard(event.button)
        self.events.append(event)

    def release_all(self) -> None:
        self.release_all_calls += 1
        for btn in sorted(list(self.held_buttons)):
            self.events.append(MouseActionEvent(kind="mouse_up", button=btn, state=MouseState.PARKED, executed_physically=False))
        self.held_buttons.clear()


@dataclass
class MouseConfig:
    """Tunable parameters for mouse-first hand interaction."""
    screen_width: int = 1920
    screen_height: int = 1080
    active_region: Tuple[float, float, float, float] = (0.15, 0.15, 0.85, 0.85)
    sensitivity: float = 1.2
    min_cutoff: float = 0.8         # Matched to AirControl 1.1 baseline for low stationary jitter
    beta: float = 0.015
    deadzone_norm: float = 0.0015
    pinch_enter_ratio: float = 0.32   # Thumb-index distance / palm scale
    pinch_release_ratio: float = 0.44 # Hysteresis release ratio
    right_click_enabled: bool = True
    right_pinch_enter_ratio: float = 0.30
    right_pinch_release_ratio: float = 0.42
    right_separation_ratio: float = 1.35
    confirm_frames: int = 2
    drag_hold_ms: int = 350
    click_cooldown_ms: int = 250
    post_drag_cooldown_ms: int = 220
    scroll_deadzone_norm: float = 0.015
    scroll_sensitivity: float = 1.0
    reacquire_frames: int = 2


class MouseInteractionEngine:
    """Deterministic mouse-first interaction state machine (shadow sink by default)."""

    def __init__(
        self,
        config: Optional[MouseConfig] = None,
        sink: Optional[MouseSink] = None,
        safety: Optional[GestureSafetyController] = None,
    ) -> None:
        self.config = config or MouseConfig()
        self.sink: MouseSink = sink or ShadowMouseSink()
        self.safety = safety or GestureSafetyController(
            release_mouse_cb=self.sink.release_all,
        )
        self.tracker = AdaptiveTracker(
            reacquire_frames=self.config.reacquire_frames,
            pointer_min_cutoff=self.config.min_cutoff,
            pointer_beta=self.config.beta,
        )
        self._filter = AdaptiveOneEuroFilter2D(
            min_cutoff=self.config.min_cutoff,
            beta=self.config.beta,
            deadzone=self.config.deadzone_norm,
        )
        self._state: MouseState = MouseState.PARKED
        self._left_pinch_frames: int = 0
        self._right_pinch_frames: int = 0
        self._pinch_start_s: Optional[float] = None
        self._right_pinch_active: bool = False
        self._left_drag_active: bool = False
        self._last_click_s: float = -1e9
        self._last_drag_end_s: float = -1e9
        self._scroll_anchor_y: Optional[float] = None
        self._last_cursor_px: Tuple[int, int] = (self.config.screen_width // 2, self.config.screen_height // 2)
        self._last_ts_s: Optional[float] = None

    @property
    def state(self) -> MouseState:
        return self._state

    @property
    def is_dragging(self) -> bool:
        return self._left_drag_active

    def _map_to_screen(self, nx: float, ny: float) -> Tuple[int, int]:
        xmin, ymin, xmax, ymax = self.config.active_region
        u = (nx - xmin) / max(1e-4, xmax - xmin)
        v = (ny - ymin) / max(1e-4, ymax - ymin)
        # Apply sensitivity centered at 0.5
        u = 0.5 + (u - 0.5) * self.config.sensitivity
        v = 0.5 + (v - 0.5) * self.config.sensitivity
        u = max(0.0, min(1.0, u))
        v = max(0.0, min(1.0, v))
        px = int(round(u * max(1, self.config.screen_width - 1)))
        py = int(round(v * max(1, self.config.screen_height - 1)))
        return px, py

    @staticmethod
    def _finger_extended(lms: Tuple[Landmark3D, ...], mcp: int, pip: int, tip: int) -> bool:
        cos_a = _cos_angle(lms[mcp], lms[pip], lms[tip])
        d_tip = _dist(lms[tip], lms[mcp])
        d_pip = max(1e-5, _dist(lms[pip], lms[mcp]))
        return cos_a > 0.45 and d_tip > d_pip * 1.05

    def _release_drag_if_held(self, ts: float, next_state: MouseState) -> List[MouseActionEvent]:
        out: List[MouseActionEvent] = []
        if self._left_drag_active:
            ev = MouseActionEvent(
                kind="mouse_up",
                x=self._last_cursor_px[0],
                y=self._last_cursor_px[1],
                button="left",
                timestamp_s=ts,
                state=next_state,
                executed_physically=False,
            )
            self.sink.emit(ev)
            out.append(ev)
            self._left_drag_active = False
            self._last_drag_end_s = ts
        return out

    def trigger_emergency_stop(self, ts: float = 0.0) -> List[MouseActionEvent]:
        """Override every state immediately, release all held buttons, enter EMERGENCY_STOP."""
        self.safety.trigger_emergency_stop()
        events = self._release_drag_if_held(ts, MouseState.EMERGENCY_STOP)
        self.sink.release_all()
        self._left_pinch_frames = 0
        self._right_pinch_frames = 0
        self._pinch_start_s = None
        self._right_pinch_active = False
        self._scroll_anchor_y = None
        self._filter.reset()
        self._state = MouseState.EMERGENCY_STOP
        return events

    def clear_emergency_stop(self) -> bool:
        if not self.safety.clear_emergency_stop(ExecutionMode.SHADOW):
            return False
        self._state = MouseState.PARKED
        return True

    def process_frame(
        self,
        timestamp_s: float,
        image_landmarks: Optional[List[Landmark3D]],
        world_landmarks: Optional[List[Landmark3D]] = None,
        handedness: str = "Unknown",
        confidence: float = 1.0,
    ) -> Tuple[MouseState, List[MouseActionEvent]]:
        """Process one timestamped frame deterministically and emit MouseActionEvents."""
        events: List[MouseActionEvent] = []

        # Priority 1: Emergency stop always overrides every state
        if self.safety.is_emergency_stopped or self._state == MouseState.EMERGENCY_STOP:
            self._state = MouseState.EMERGENCY_STOP
            return self._state, events

        # Priority 2: Safety mode / ULTRON preemption via InputArbitrator
        allowed, _ = self.safety.can_authorize()
        if not allowed:
            events.extend(self._release_drag_if_held(timestamp_s, MouseState.PARKED))
            self._scroll_anchor_y = None
            self._left_pinch_frames = 0
            self._right_pinch_frames = 0
            self._pinch_start_s = None
            self._right_pinch_active = False
            self._state = MouseState.PARKED
            return self._state, events

        # Non-finite / non-monotonic timestamp guard
        if not math.isfinite(timestamp_s):
            return self._state, events
        if self._last_ts_s is not None and timestamp_s <= self._last_ts_s:
            return self._state, events
        self._last_ts_s = timestamp_s

        # Priority 3: Tracking loss / stall / low confidence
        frame, _, health = self.tracker.ingest(
            timestamp_s=timestamp_s,
            image_landmarks=image_landmarks,
            world_landmarks=world_landmarks,
            handedness=handedness,
            confidence=confidence,
        )
        if frame is None or health != TrackingHealth.HEALTHY:
            if frame is None:
                events.extend(self._release_drag_if_held(timestamp_s, MouseState.TRACKING_LOST))
                self.safety.on_tracking_loss()
                self._left_pinch_frames = 0
                self._right_pinch_frames = 0
                self._pinch_start_s = None
                self._right_pinch_active = False
                self._scroll_anchor_y = None
                self._filter.reset()
                self._state = MouseState.TRACKING_LOST
            return self._state, events

        # Select metric world landmarks for geometry (fallback to image landmarks)
        use_world = frame.world_landmarks is not None and len(frame.world_landmarks) >= 21
        geo = frame.world_landmarks if use_world else frame.image_landmarks
        scale = palm_scale(geo, is_world=use_world)

        d_ti = _dist(geo[4], geo[8]) / scale   # Thumb-Index normalized
        d_tm = _dist(geo[4], geo[12]) / scale  # Thumb-Middle normalized

        ix_ext = self._finger_extended(geo, 5, 6, 8)
        md_ext = self._finger_extended(geo, 9, 10, 12)
        rg_ext = self._finger_extended(geo, 13, 14, 16)
        pk_ext = self._finger_extended(geo, 17, 18, 20)

        # Pointer coordinate ALWAYS comes from normalized image landmark #8
        sx, sy = self._filter.filter(frame.image_landmarks[8].x, frame.image_landmarks[8].y, timestamp_s)
        px, py = self._map_to_screen(sx, sy)

        # Priority 4: Active LEFT_DRAG continuation or release
        if self._left_drag_active:
            if d_ti > self.config.pinch_release_ratio:
                events.extend(self._release_drag_if_held(timestamp_s, MouseState.CURSOR_MOVE))
                self._pinch_start_s = None
                self._left_pinch_frames = 0
                self._state = MouseState.CURSOR_MOVE
            else:
                self._last_cursor_px = (px, py)
                ev = MouseActionEvent("move", x=px, y=py, timestamp_s=timestamp_s, state=MouseState.LEFT_DRAG)
                self.sink.emit(ev)
                events.append(ev)
                self._state = MouseState.LEFT_DRAG
            return self._state, events

        # Priority 5: RIGHT_CLICK (Thumb + Middle pinch with strict separation ratio)
        right_hit = (
            self.config.right_click_enabled
            and not self._pinch_start_s
            and d_tm < self.config.right_pinch_enter_ratio
            and d_ti > d_tm * self.config.right_separation_ratio
        )
        if right_hit:
            self._right_pinch_frames += 1
            if self._right_pinch_frames >= self.config.confirm_frames and not self._right_pinch_active:
                self._right_pinch_active = True
                self._state = MouseState.RIGHT_CLICK
                return self._state, events
        elif self._right_pinch_active:
            if d_tm > self.config.right_pinch_release_ratio:
                self._right_pinch_active = False
                self._right_pinch_frames = 0
                if (timestamp_s - self._last_click_s) * 1000.0 >= self.config.click_cooldown_ms:
                    self._last_click_s = timestamp_s
                    ev = MouseActionEvent("click", x=self._last_cursor_px[0], y=self._last_cursor_px[1], button="right", timestamp_s=timestamp_s, state=MouseState.RIGHT_CLICK)
                    self.sink.emit(ev)
                    events.append(ev)
                self._state = MouseState.CURSOR_MOVE
                return self._state, events
            self._state = MouseState.RIGHT_CLICK
            return self._state, events
        else:
            self._right_pinch_frames = 0

        # Priority 6: LEFT_CLICK / LEFT_DRAG (Thumb + Index pinch with hysteresis)
        left_hit = d_ti < self.config.pinch_enter_ratio
        if left_hit:
            self._scroll_anchor_y = None
            self._left_pinch_frames += 1
            if self._left_pinch_frames >= self.config.confirm_frames:
                if self._pinch_start_s is None:
                    self._pinch_start_s = timestamp_s
                held_ms = (timestamp_s - self._pinch_start_s) * 1000.0
                if held_ms >= self.config.drag_hold_ms:
                    # Enter drag mode once
                    self._left_drag_active = True
                    self.safety.track_held_button("left")
                    ev = MouseActionEvent("mouse_down", x=self._last_cursor_px[0], y=self._last_cursor_px[1], button="left", timestamp_s=timestamp_s, state=MouseState.LEFT_DRAG)
                    self.sink.emit(ev)
                    events.append(ev)
                    self._state = MouseState.LEFT_DRAG
                    return self._state, events
                self._state = MouseState.LEFT_CLICK
                return self._state, events
        elif self._pinch_start_s is not None:
            if d_ti > self.config.pinch_release_ratio:
                self._pinch_start_s = None
                self._left_pinch_frames = 0
                in_post_drag = (timestamp_s - self._last_drag_end_s) * 1000.0 < self.config.post_drag_cooldown_ms
                in_cooldown = (timestamp_s - self._last_click_s) * 1000.0 < self.config.click_cooldown_ms
                if not in_post_drag and not in_cooldown:
                    self._last_click_s = timestamp_s
                    ev = MouseActionEvent("click", x=self._last_cursor_px[0], y=self._last_cursor_px[1], button="left", timestamp_s=timestamp_s, state=MouseState.LEFT_CLICK)
                    self.sink.emit(ev)
                    events.append(ev)
                self._state = MouseState.CURSOR_MOVE
                return self._state, events
            self._state = MouseState.LEFT_CLICK
            return self._state, events
        else:
            self._left_pinch_frames = 0

        # Priority 7: SCROLL (Index + Middle extended, Ring + Pinky curled; freezes cursor XY!)
        if ix_ext and md_ext and not rg_ext and not pk_ext:
            mid_y = (frame.image_landmarks[8].y + frame.image_landmarks[12].y) * 0.5
            if self._scroll_anchor_y is None:
                self._scroll_anchor_y = mid_y
            else:
                dy = mid_y - self._scroll_anchor_y
                if abs(dy) >= self.config.scroll_deadzone_norm:
                    # Moving hand UP (dy < 0) scrolls UP (+delta); DOWN (dy > 0) scrolls DOWN (-delta)
                    raw_delta = -dy * 120.0 * self.config.scroll_sensitivity
                    delta = int(round(raw_delta))
                    if delta != 0:
                        ev = MouseActionEvent("scroll", x=self._last_cursor_px[0], y=self._last_cursor_px[1], scroll_delta=delta, timestamp_s=timestamp_s, state=MouseState.SCROLL)
                        self.sink.emit(ev)
                        events.append(ev)
                        self._scroll_anchor_y = mid_y
            self._state = MouseState.SCROLL
            return self._state, events
        else:
            self._scroll_anchor_y = None

        # Priority 8: CURSOR_MOVE (Index only extended)
        if ix_ext and not md_ext and not rg_ext and not pk_ext:
            self._last_cursor_px = (px, py)
            ev = MouseActionEvent("move", x=px, y=py, timestamp_s=timestamp_s, state=MouseState.CURSOR_MOVE)
            self.sink.emit(ev)
            events.append(ev)
            self._state = MouseState.CURSOR_MOVE
            return self._state, events

        # Neutral pose -> PARKED (cursor stays put)
        self._state = MouseState.PARKED
        return self._state, events
