# AirControl 2.0 — Mouse-First Interaction Architecture

**Module:** `core/aircontrol2/mouse_interaction.py`  
**Default Sink:** `ShadowMouseSink` (in-memory only — zero real OS mouse or keyboard input).  
**Exported from:** `core/aircontrol2/__init__.py`

---

## 1. Design Principle

AirControl 2.0 prioritizes controlling Windows like a **normal mouse** over arbitrary app-launch gestures:
- Built-in dynamic gestures (`builtin_swipe_right`, `builtin_swipe_left`, `builtin_circle_cw`) default to `command_id="none"` (observe-only).
- Pointer screen position **always** comes from normalized image landmark `#8` (index fingertip), never world coordinates.
- Geometric classification (finger extension, thumb-index and thumb-middle pinch ratios) prefers metric `world_landmarks` normalized by robust multi-axis `palm_scale()`, falling back to `image_landmarks` when world landmarks are absent.

---

## 2. Core Components

- **`MouseState`:** `PARKED`, `CURSOR_MOVE`, `LEFT_CLICK`, `LEFT_DRAG`, `SCROLL`, `RIGHT_CLICK`, `TRACKING_LOST`, `EMERGENCY_STOP`.
- **`MouseActionEvent`:** Immutable event with `kind` (`move | click | mouse_down | mouse_up | scroll`), `x`, `y`, `button`, `scroll_delta`, `timestamp_s`, `state`, `executed_physically` (always `False` in `ShadowMouseSink`).
- **`MouseSink` / `ShadowMouseSink`:** Decoupled output protocol. `ShadowMouseSink` records emitted events and tracks `held_buttons` purely in memory; `release_all()` emits balanced `mouse_up` events for any held button.
- **`MouseConfig`:** Key defaults:
  - `screen_width=1920`, `screen_height=1080`, `active_region=(0.15, 0.15, 0.85, 0.85)`, `sensitivity=1.2`
  - `min_cutoff=0.8`, `beta=0.015`, `deadzone_norm=0.0015` (matched to AirControl 1.1 baseline)
  - `pinch_enter_ratio=0.32`, `pinch_release_ratio=0.44` (left-pinch hysteresis)
  - `right_click_enabled=True`, `right_pinch_enter_ratio=0.30`, `right_pinch_release_ratio=0.42`, `right_separation_ratio=1.35`
  - `confirm_frames=2`, `drag_hold_ms=350`, `click_cooldown_ms=250`, `post_drag_cooldown_ms=220`
  - `scroll_deadzone_norm=0.015`, `scroll_sensitivity=1.0`, `reacquire_frames=2`

---

## 3. Deterministic Priority & State-Transition Table

Evaluated strictly top-to-bottom on every `MouseInteractionEngine.process_frame()` call. Only one state wins per frame; contradictory mouse actions cannot fire simultaneously.

| Priority | Condition | State | Action / Event Emitted | Safety Invariant |
|---|---|---|---|---|
| 1 | `safety.is_emergency_stopped` or current state is `EMERGENCY_STOP` | `EMERGENCY_STOP` | None (all held inputs already released on entry) | Overrides every other state; requires explicit `clear_emergency_stop()`. |
| 2 | `not safety.can_authorize()[0]` (mode `PARKED`/`TRAINING`, or ULTRON holds `InputArbitrator`) | `PARKED` | `mouse_up` if dragging; resets pinch/scroll anchors | Immediately yields control to ULTRON preemption. |
| 3 | Missing/invalid landmarks, low confidence, stall, or `health != HEALTHY` | `TRACKING_LOST` (when `frame is None`) | `mouse_up` if dragging; `safety.on_tracking_loss()`; resets filter & gesture state | Prevents stuck mouse buttons and post-loss cursor jumps. |
| 4 | Active `LEFT_DRAG` | `LEFT_DRAG` → `CURSOR_MOVE` on `d_ti > pinch_release_ratio` | `move` while held; `mouse_up` on release (sets `_last_drag_end_s`) | Post-drag cooldown suppresses phantom left click on release. |
| 5 | `right_click_enabled`, no active left pinch, `d_tm < right_pinch_enter_ratio`, `d_ti > d_tm * right_separation_ratio` | `RIGHT_CLICK` | Single `click (button="right")` upon release past `right_pinch_release_ratio` | Disambiguated from left pinch by separation ratio; one click per gesture. |
| 6 | `d_ti < pinch_enter_ratio` (confirmed `>= confirm_frames`) | `LEFT_CLICK` or `LEFT_DRAG` (`held_ms >= drag_hold_ms`) | Short release → single `click (button="left")`. Hold past threshold → single `mouse_down`, enters `LEFT_DRAG`. | Hysteresis prevents chatter; sustained pinch never repeats clicks. |
| 7 | Index + Middle extended, Ring + Pinky curled | `SCROLL` | Relative Y `scroll` event when `|dy| >= scroll_deadzone_norm`; UP (`dy < 0`) → positive delta | Cursor X/Y remains frozen while scrolling. |
| 8 | Index only extended | `CURSOR_MOVE` | Filtered, active-region mapped `move` event | Smooth pointer control with deadzone and One Euro filtering. |
| 9 | Any other pose | `PARKED` | None | Cursor stays put; prevents accidental motion during neutral/unknown poses. |

---

## 4. Integration Boundaries
- **Not wired** into `gui/window.py`, `ui.py`, or any live Win32/PyAutoGUI mouse driver.
- **Does not replace** AirControl 1.1 (`core/gesture_*.py`, `core/hand_tracker.py`, `actions/gesture_control.py`, `gui/aircontrol_overlay.py`).
- **Timestamp hygiene:** Non-finite or non-monotonic timestamps (`<= _last_ts_s`) return immediately without mutating state.
