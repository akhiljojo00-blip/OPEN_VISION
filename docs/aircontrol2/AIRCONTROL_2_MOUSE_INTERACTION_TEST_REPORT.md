# AirControl 2.0 — Mouse Interaction Test Report

All results are strictly separated by evidence tier.

---

## 1. Unit & State-Machine Tests (`ShadowMouseSink`, synthetic metric hands)

Executed via:
```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
py -3.13 -m unittest tests.test_aircontrol2 tests.test_aircontrol2_mouse_and_security -v
```
Result: **`33 / 33 passed`** in `0.484s` (exit code `0`).

| Test Case (`tests/test_aircontrol2_mouse_and_security.py`) | Verified Behavior | Status |
|---|---|---|
| `test_index_only_moves_cursor_smoothly_and_never_physical` | Enters `CURSOR_MOVE`, emits 1 `move` event with `executed_physically=False`. | **VERIFIED (Unit)** |
| `test_short_pinch_single_left_click_no_repeat` | 4 held pinch frames (< 350 ms) emit 0 clicks; release emits **exactly 1** left click. | **VERIFIED (Unit)** |
| `test_pinch_hold_drag_and_release_with_post_drag_cooldown` | Holding past `drag_hold_ms` emits `mouse_down`, moves during `LEFT_DRAG`, releases with `mouse_up` and **0** phantom clicks. | **VERIFIED (Unit)** |
| `test_index_middle_scroll_freezes_cursor` | Moving hand UP emits positive `scroll_delta` while `_last_cursor_px` remains unchanged. | **VERIFIED (Unit)** |
| `test_right_click_thumb_middle_disambiguated` | Thumb-middle pinch emits **exactly 1** right click on release without conflicting with left pinch. | **VERIFIED (Unit)** |
| `test_tracking_loss_ultron_preemption_and_estop_release_drag` | Active drag released on `None` frame (`TRACKING_LOST`), on ULTRON `InputArbitrator` preemption (`PARKED`), and on `trigger_emergency_stop()` (`EMERGENCY_STOP` suppresses subsequent frames). | **VERIFIED (Unit)** |

---

## 2. Integration Tests (Engine + Safety + Profile + UI)
- `AirControl2Engine` dynamic shadow authorization, profile CRUD, conflict detection, and headless PyQt6 `GestureStudio` smoke test — **VERIFIED (Integration, inside `33 / 33`)**.
- AirControl 1.1 & existing VISION security regression suite (`tests.test_aircontrol`, `tests.test_security`) — **VERIFIED (`94 / 94 passed` in `7.432s`)**.

---

## 3. Matched Filter Jitter Simulation (`N = 300`, `seed = 42`, `±0.008` norm @ 1920 px)

Compares AirControl 1.1 (`core.gesture_mapper.OneEuroFilter`, two 1D instances) vs AirControl 2.0 (`AdaptiveOneEuroFilter2D` with `MouseConfig` defaults `min_cutoff=0.8, beta=0.015, deadzone_norm=0.0015`) on identical synthetic noisy stationary input streams:

| Timing Profile | Raw RMS | AirControl 1.1 RMS | AirControl 2.0 `MouseConfig` RMS |
|---|---|---|---|
| Regular 30 FPS (`dt = 1/30 s`, `N = 300`) | `12.697 px` | `3.730 px` | `3.665 px` |
| Irregular (`dt ~ U(0.016, 0.095) s`, `N = 300`, `dt seed = 7`) | `12.697 px` | `4.712 px` | `4.662 px` |

*(Reproduced directly in Python 3.13.17 during this verification pass. This is a stationary filter simulation, NOT a physical webcam measurement.)*

---

## 4. Physical Webcam & Desktop Interaction Validation

- Live cursor targeting on Windows display scaling (100% / 125% / 150%): **NOT VERIFIED**
- Real-hand left click, right click, drag-and-drop, scroll ergonomics: **NOT VERIFIED**
- Physical camera disconnect / stall recovery: **NOT VERIFIED**
- Browser tab selection / close / window chrome targeting: **NOT VERIFIED**
- End-to-end physical latency (`VideoCapture.read()` → MediaPipe → mouse sink): **NOT VERIFIED**
