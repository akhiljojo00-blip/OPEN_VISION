# VISION AirControl 2.0 — Milestone 1.1 Audit Report

**Scope:** All 13 modules in `core/aircontrol2/`, `gui/gesture_studio.py`, and `tests/test_aircontrol2.py`.  
**Environment:** Windows 11 (`10.0.26300`), Python `3.13.17`, 12 logical CPUs, 15.64 GB RAM, `mediapipe 1.2.3`, `opencv-python 4.14.0`, `numpy 2.5.3`.

## Defect Inventory & Severity Classification

| ID | Severity | Module | Root Cause | Status |
|---|---|---|---|---|
| **M11-01** | **HIGH** | `gesture_trainer.py` | Static LOO validation reused `std` computed across **all** samples (including held-out `vecs[idx]`), leaking variance into evaluation score. | **FIXED** |
| **M11-02** | **HIGH** | `models.py`, `gesture_registry.py` | `from_dict()` and `save()` accepted non-finite floats (`NaN`/`inf`), `bool` as numeric, wrong `feature_mean` dimensions, oversized trajectories, and `NaN` clamping bugs (`min(0.99, nan)`). | **FIXED** |
| **M11-03** | **HIGH** | `models.py`, `gesture_profile_manager.py` | `profile_id` and `gesture_id` were unsanitized, enabling potential path traversal (`../../evil`) in `save_active_to_disk()`; `export_profile()` lacked symlink refusal. | **FIXED** |
| **M11-04** | **HIGH** | `gesture_safety.py` | `set_mode(SHADOW)` silently cleared `_emergency_stopped`; `trigger_emergency_stop()` ran release callbacks before locking `_emergency_stopped = True`; default hook key was `"aircontrol2"` instead of `OWNER_AIRCONTROL` when coordinating with ULTRON preemption. | **FIXED** |
| **M11-05** | **HIGH** | `gesture_command_mapper.py` | `is_safe_url()` accepted CRLF/whitespace, userinfo (`user:pass@`), and malformed ports; `authorize_and_simulate()` did not reject forged non-`ExecutionMode` values. | **FIXED** |
| **M11-06** | **MEDIUM** | `gui/gesture_studio.py` | `_on_train()` passed `acknowledge_conflicts=True` unconditionally (bypassing conflict gate); `_kind_combo` did not sync `trainer.kind`; missing `closeEvent()` shutdown cleanup. | **FIXED** |
| **M11-07** | **MEDIUM** | `static_gesture_recognizer.py` | Missing non-finite/non-monotonic timestamp guard; competing pose below `enter_thr` could drop a currently held gesture inside its hysteresis band. | **FIXED** |
| **M11-08** | **MEDIUM** | `dynamic_gesture_recognizer.py` | Missing non-finite timestamp and `< 21` landmark guards when invoked directly without `AdaptiveTracker`. | **FIXED** |
| **M11-09** | **MEDIUM** | `gesture_registry.py` | `save()` mutated caller's `gesture.acknowledged_conflicts` list in-place before copying. | **FIXED** |
| **M11-10** | **LOW** | `core/aircontrol2/__init__.py` | No explicit `shutdown()` helper to clear buffers, release inputs, and unregister hooks on lifecycle teardown. | **FIXED** |
| **M11-11** | **INFO** | `gui/gesture_studio.py` | Standalone widget not yet wired into main VISION HUD (`gui/window.py`), intentionally deferred until physical webcam validation. | **DEFERRED** |
