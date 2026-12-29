# VISION AirControl 2.0 — Milestone 1.1 Fixes Applied

| File | Fixes Applied |
|---|---|
| `core/aircontrol2/models.py` | Added `validate_safe_id()`, `_finite_float()`, `_finite_int()`, `validate_feature_vector()` (exact 24 finite floats), `validate_trajectory()` (2..128 finite 2D/3D points), `GestureDefinition.validate()`, and strict key/`gesture_id` matching in `GestureProfile.from_dict()`. |
| `core/aircontrol2/gesture_trainer.py` | Recomputed `o_mean` **and** `o_std` strictly from `others` inside the LOO validation loop (zero held-out leakage). |
| `core/aircontrol2/gesture_safety.py` | `set_mode()` refuses to clear `_emergency_stopped`; `trigger_emergency_stop()` locks state **before** invoking release callbacks; invalid `ExecutionMode` raises `ValueError`; default `hook_name` aligned with `input_arbitrator.OWNER_AIRCONTROL`. |
| `core/aircontrol2/gesture_command_mapper.py` | Hardened `is_safe_url()` (rejects control chars, whitespace, userinfo, invalid ports); enforced `isinstance(mode, ExecutionMode)` and `result.executed = False` at dispatch boundary. |
| `core/aircontrol2/gesture_profile_manager.py` | Added symlink refusal in `export_profile()` and `is_relative_to()` containment + `validate_safe_id()` in `save_active_to_disk()`. |
| `core/aircontrol2/gesture_registry.py` | Deep-copies candidate before validation/conflict-ack mutation; calls `candidate.validate()` before saving into active registry. |
| `core/aircontrol2/static_gesture_recognizer.py` | Added non-finite/non-monotonic timestamp guards and hysteresis priority for currently held gesture. |
| `core/aircontrol2/dynamic_gesture_recognizer.py` | Added non-finite timestamp and `< 21` landmark guards. |
| `core/aircontrol2/__init__.py` | Added `AirControl2Engine.shutdown()` cleanup method. |
| `gui/gesture_studio.py` | Removed silent `acknowledge_conflicts=True` bypass from `_on_train()`, added `_on_kind_changed()` trainer sync, explicit emergency-stop clearing on user mode selection, and `closeEvent()` calling `engine.shutdown()`. |
| `tests/test_aircontrol2.py` | Added 10 targeted regression tests covering every defect above (`TestMilestone11HardeningRegressions`). |

**Unchanged boundaries:** Existing AirControl 1.1 (`core/gesture_*.py`, `core/hand_tracker.py`, `actions/gesture_control.py`, `gui/aircontrol_overlay.py`), ULTRON, voice, Gmail, `gui/window.py`, `ui.py`, and `config/api_keys.json` were not modified.
