# VISION AirControl 2.0 — Milestone 1.1 Architecture Conformance

| Requirement | Status | Evidence |
|---|---|---|
| Isolated under `core/aircontrol2/` | **CONFORMANT** | All 13 engine modules live in `core/aircontrol2/` |
| Gesture Studio under `gui/gesture_studio.py` | **CONFORMANT** | Uses `gui.theme.C` and `gui.style`; not wired into main HUD yet |
| AirControl 1.1 untouched & recoverable | **CONFORMANT** | Zero edits to `core/gesture_*.py`, `core/hand_tracker.py`, `actions/gesture_control.py`, `gui/aircontrol_overlay.py` |
| Reuses MediaPipe `HandTracker` (no duplicate capture) | **CONFORMANT** | `AdaptiveTracker.ingest()` accepts existing landmark frames |
| Reuses `InputArbitrator` | **CONFORMANT** | `GestureSafetyController` registers under `OWNER_AIRCONTROL`; ULTRON preemption tested |
| No extra deps / AI models / cloud calls | **CONFORMANT** | Pure Python stdlib + existing `PyQt6`/`numpy`/`opencv` |
| Default mode `SHADOW`; no physical actuation | **CONFORMANT** | `executed=False` enforced at dispatch boundary |
| `TRAINING` / `PARKED` locked out | **CONFORMANT** | Verified by automated tests |
| `ultron_enabled=False`, `manual_hardware_verified=False` | **CONFORMANT** | Untouched |
| Physical webcam validation | **NOT VERIFIED** | Deferred to user hardware validation phase |
| No Git commit or push | **CONFORMANT** | Zero Git mutations performed |

**Final Milestone 1.1 Acceptance Status:** **COMPLETE (Shadow/Training Scope)** — ready for user review before any Milestone 2 live-camera or HUD integration work.
