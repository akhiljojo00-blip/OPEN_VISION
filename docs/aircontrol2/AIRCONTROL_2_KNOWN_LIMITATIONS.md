# AirControl 2.0 — Known Limitations

1. **Physical hardware validation is `NOT VERIFIED`:** All AirControl 2.0 tests so far used deterministic synthetic landmark sequences, headless Qt (`QT_QPA_PLATFORM=offscreen`), and `ShadowMouseSink`. Live webcam accuracy, lighting robustness, occlusion behavior, and end-to-end camera-to-cursor latency have NOT been measured on real hardware.
2. **Physical OS mouse/keyboard dispatch is intentionally disabled:** `MouseInteractionEngine` defaults to `ShadowMouseSink` and `AirControl2Engine` defaults to `ExecutionMode.SHADOW`. No live Win32/PyAutoGUI actuation adapter is connected or enabled.
3. **No HUD wiring:** `gui/gesture_studio.py` remains standalone and is not connected to `gui/window.py` or `ui.py`.
4. **Right-click thumb-middle disambiguation on real hands:** Synthetic separation tests pass (`right_separation_ratio=1.35`), but real-hand forearm pitch and finger coupling may require tuning or disabling `right_click_enabled` after physical trials.
5. **Left-hand symmetry & mirroring:** Real-camera horizontal mirroring and left-handed ergonomics require live validation against the active `HandTracker` flip setting.
6. **Productivity profile defaults:** While `build_builtin_dynamic_gestures()` now defaults `builtin_swipe_right`, `builtin_swipe_left`, and `builtin_circle_cw` to `"none"`, the opt-in `"productivity"` profile in `gesture_profile_manager.py` still assigns `shortcut_tab_next` / `shortcut_undo`.
7. **Symlink creation test coverage on Windows:** `load_all_from_disk()` checks `is_symlink()` on both `storage_dir` and `.json` files, but automated unit tests did not create live NTFS symlinks (which require elevated privileges or Developer Mode).
8. **In-process trust boundary:** Python modules running inside the same process share memory; `GestureSafetyController` and `ShadowMouseSink` enforce architectural boundaries but are not an OS sandbox against malicious in-process code.
9. **Pre-existing dependency warning:** `gui/metrics.py:158` emits `FutureWarning: The pynvml package is deprecated` during test runs (outside AirControl 2.0 scope).
10. **Filter benchmark scope:** The matched jitter comparison (`3.665 px` vs `3.730 px` at 30 FPS; `4.662 px` vs `4.712 px` at irregular intervals) measures stationary synthetic noise reduction only — it does not measure moving-target phase lag or real webcam sensor noise.
