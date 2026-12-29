# AirControl 2.0 — Adversarial & Regression Test Report

**Environment:** Windows 11 (`10.0.26300-SP0`), Python `3.13.17`, `mediapipe 1.2.3`, `opencv-python 4.14.0`, `numpy 2.5.3`.

---

## 1. Executed Commands & Actual Results

### Command 1 — AirControl 2.0 + Adversarial Security + Mouse-First Suite
```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
py -3.13 -m unittest tests.test_aircontrol2 tests.test_aircontrol2_mouse_and_security -v
```
- **Result:** `Ran 33 tests in 0.484s` — **`OK`** (33 passed, 0 failed, exit code `0`).

### Command 2 — AirControl 1.1 & Existing VISION Security Regression Suite
```powershell
py -3.13 -m unittest tests.test_aircontrol tests.test_security
```
- **Result:** `Ran 94 tests in 7.432s` — **`OK`** (94 passed, 0 failed, exit code `0`).
- **Observed non-failing warning:** `FutureWarning: The pynvml package is deprecated` in `gui/metrics.py:158` (pre-existing baseline).

---

## 2. Adversarial Security Tests Executed (`tests/test_aircontrol2_mouse_and_security.py`)

| Test Name | Security Invariant Tested | Result |
|---|---|---|
| `test_fail_closed_safety_allowed_default_and_strict_bool_confirm` | Omitting `safety_allowed` fails closed (`authorized=False`, `executed=False`). Truthy non-booleans (`"yes"`, `1`, `{"approved": False}`, `["ok"]`) fail strict `is True` confirmation check. Strict `True` authorizes in `SHADOW` with `executed=False`. | **PASS** |
| `test_register_url_command_rejects_bad_command_id` | Rejects `"../evil"` and `"bad id!"`; accepts `"safe_docs"` with `https://example.com`. | **PASS** |
| `test_release_callback_exception_tracked_and_stop_locked_first` | Verifies `_emergency_stopped` is already `True` *inside* release callback; exceptions increment `release_errors == 2` instead of hiding failures; `clear_emergency_stop("live")` raises `ValueError`; clearing to `SHADOW` denied while ULTRON owns `InputArbitrator`. | **PASS** |
| `test_corrupt_profile_error_reported_and_repeated_shutdown_idempotent` | Malformed `corrupt.json` recorded in `pm.load_errors` (`loaded == 0`). Repeated `AirControl2Engine.shutdown()` succeeds idempotently. | **PASS** |

## 3. Earlier Milestone 1.1 Security & Edge-Case Tests Re-Executed (`tests/test_aircontrol2.py`)

- `test_rejects_malformed_and_non_monotonic_timestamps` — **PASS**
- `test_stale_timestamp_resets_without_lag` — **PASS**
- `test_loss_low_conf_stall_and_reacquire` — **PASS**
- `test_conflict_gate_blocks_duplicate_static_pose` — **PASS**
- `test_loo_validation_no_leakage_and_held_out_generalization` — **PASS**
- `test_profile_and_model_reject_malformed_and_traversal` — **PASS**
- `test_registry_concurrent_crud_thread_safety` — **PASS**
- `test_registry_rejects_invalid_and_does_not_mutate_caller` — **PASS**
- `test_set_mode_cannot_bypass_emergency_stop` — **PASS**
- `test_static_and_dynamic_non_monotonic_and_malformed_frames` — **PASS**
- `test_studio_train_does_not_bypass_conflict_gate_and_syncs_kind` — **PASS**
- `test_url_and_mode_dispatch_boundaries` — **PASS** *(updated to pass `safety_allowed=True` explicitly to test confirmation gate under fail-closed default)*
- `test_command_mapper_security_and_training_lockout` — **PASS**
- `test_gesture_studio_headless_qt_smoke` — **PASS**
- `test_input_arbitrator_preemption_and_emergency_stop` — **PASS**
- `test_profile_export_import_validation` — **PASS**
- `test_incomplete_arc_not_classified_as_swipe` — **PASS**

## 4. Test Scope Honesty
- **Total automated tests run in this verification:** `33 + 94 = 127` passing (`0` failing).
- **Physical webcam tests:** **NOT VERIFIED** (requires live user hardware).
- **Physical OS mouse/keyboard dispatch:** **NOT ENABLED** (`ShadowMouseSink` only).
