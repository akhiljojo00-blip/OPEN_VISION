# AirControl 2.0 — Source-Level Security Verification

**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Version:** `2.0.0-shadow`  
**Default safety posture:** `ExecutionMode.SHADOW`, `ShadowMouseSink` (zero physical mouse/keyboard calls), `ultron_enabled=False`, `manual_hardware_verified=False`.

This document records verified source-level security invariants using verbatim excerpts and exact line numbers from the current repository files, alongside the regression tests executed in this audit.

---

## 1. Newly Discovered & Fixed Defects (Fail-Open / Hardening Pass)

### SEC-01 (HIGH) — `authorize_and_simulate()` defaulted to `safety_allowed=True`
- **File:** `core/aircontrol2/gesture_command_mapper.py`
- **Function:** `GestureCommandMapper.authorize_and_simulate`
- **Lines:** 120–126
- **Risk:** Callers omitting `safety_allowed` bypassed the safety gate check and could authorize commands in `SHADOW` mode without proving `GestureSafetyController.can_authorize()` passed.
- **Verified fix excerpt (lines 120–126):**
```python
    def authorize_and_simulate(
        self,
        result: RecognitionResult,
        mode: ExecutionMode,
        *,
        safety_allowed: bool = False,
        safety_reason: str = "",
    ) -> CommandDispatchRecord:
```
- **Regression test:** `tests.test_aircontrol2_mouse_and_security.TestAdversarialSecurityInvariants.test_fail_closed_safety_allowed_default_and_strict_bool_confirm` — **PASS**.
- **Collateral test fix:** `tests/test_aircontrol2.py:449` (`test_url_and_mode_dispatch_boundaries`) updated to pass `safety_allowed=True` explicitly when testing the downstream `requires_confirmation` gate — **PASS**.

### SEC-02 (HIGH) — Truthy non-boolean confirmation callback return accepted
- **File:** `core/aircontrol2/gesture_command_mapper.py`
- **Function:** `GestureCommandMapper.authorize_and_simulate`
- **Lines:** 209–216
- **Invariant:** Matches `core/confirm.py:14` (`Only strict boolean accepted is True approves`). Non-boolean truthy values (`"yes"`, `1`, `{"approved": False}`, `["ok"]`) must NOT approve sensitive commands.
- **Verified fix excerpt (lines 209–216):**
```python
        if cmd.requires_confirmation:
            approved = False
            if self._confirm_callback is not None:
                try:
                    # Fail-closed strict boolean check (mirrors core.confirm invariant)
                    approved = (self._confirm_callback(cmd) is True)
                except Exception:
                    approved = False
```
- **Regression test:** `test_fail_closed_safety_allowed_default_and_strict_bool_confirm` — **PASS**.

### SEC-03 (MEDIUM) — `register_url_command()` lacked `validate_safe_id()` enforcement
- **File:** `core/aircontrol2/gesture_command_mapper.py`
- **Function:** `GestureCommandMapper.register_url_command`
- **Lines:** 92–100
- **Invariant:** Both URL scheme/host/userinfo/port/whitespace (`is_safe_url`) AND `command_id` (`validate_safe_id`) must pass before catalog insertion.
- **Verified fix excerpt (lines 92–100):**
```python
    def register_url_command(self, command_id: str, label: str, url: str) -> bool:
        """Register an approved http/https URL command. Rejects unsafe schemes and IDs."""
        if not is_safe_url(url):
            return False
        try:
            cid = validate_safe_id(command_id, "command_id")
        except ValueError:
            return False
```
- **Regression test:** `test_register_url_command_rejects_bad_command_id` — **PASS**.

### SEC-04 (MEDIUM) — `clear_emergency_stop()` lacked `ExecutionMode` validation & ULTRON lease check; release exceptions silently swallowed
- **File:** `core/aircontrol2/gesture_safety.py`
- **Functions:** `_clear_held_and_release_locked` (lines 90–103), `trigger_emergency_stop` (lines 126–131), `clear_emergency_stop` (lines 137–145)
- **Invariant:** Emergency stop MUST lock `_emergency_stopped = True` and `_mode = ExecutionMode.PARKED` *before* invoking release callbacks; callback errors MUST be counted in `release_errors` rather than silently discarded; `clear_emergency_stop()` MUST reject invalid `ExecutionMode` values and refuse clearing to a non-`PARKED` mode while `InputArbitrator` is held by ULTRON.
- **Verified fix excerpt (lines 90–103):**
```python
    def _clear_held_and_release_locked(self) -> None:
        self._held_buttons.clear()
        self._held_modifiers.clear()
        self._release_events += 1
        if self._release_mouse_cb is not None:
            try:
                self._release_mouse_cb()
            except Exception:
                self._release_errors += 1
        if self._release_modifiers_cb is not None:
            try:
                self._release_modifiers_cb()
            except Exception:
                self._release_errors += 1
```
- **Verified fix excerpt (lines 126–145):**
```python
    def trigger_emergency_stop(self) -> None:
        """Immediate safe halt: lock stop state FIRST, then release all inputs."""
        with self._lock:
            self._emergency_stopped = True
            self._mode = ExecutionMode.PARKED
            self._clear_held_and_release_locked()

    def on_tracking_loss(self) -> None:
        """Release any held inputs immediately upon tracking loss or camera stall."""
        self.release_all_inputs()

    def clear_emergency_stop(self, target_mode: ExecutionMode = ExecutionMode.PARKED) -> bool:
        if not isinstance(target_mode, ExecutionMode):
            raise ValueError(f"Invalid ExecutionMode: {target_mode!r}")
        if target_mode != ExecutionMode.PARKED and not input_arbitrator.can_act(input_arbitrator.OWNER_AIRCONTROL):
            return False
        with self._lock:
            self._emergency_stopped = False
            self._mode = target_mode
        return True
```
- **Regression test:** `test_release_callback_exception_tracked_and_stop_locked_first` — **PASS**.

### SEC-05 (MEDIUM) — `load_all_from_disk()` did not reject symlink `storage_dir` or surface load errors
- **File:** `core/aircontrol2/gesture_profile_manager.py`
- **Function:** `GestureProfileManager.load_all_from_disk`
- **Lines:** 143–157
- **Invariant:** Symlinked storage directories and symlinked profile files are refused; corrupt files are recorded in `self.load_errors` instead of failing silently.
- **Verified fix excerpt (lines 143–157):**
```python
    def load_all_from_disk(self) -> int:
        self.load_errors: List[str] = []
        if not self.storage_dir.exists() or self.storage_dir.is_symlink():
            return 0
        loaded = 0
        for p in sorted(self.storage_dir.glob("*.json")):
            if p.is_symlink():
                self.load_errors.append(f"Skipped symlink: {p.name}")
                continue
            try:
                self.import_profile(p, overwrite=True)
                loaded += 1
            except Exception as exc:
                self.load_errors.append(f"{p.name}: {type(exc).__name__}: {exc}")
        return loaded
```
- **Regression test:** `test_corrupt_profile_error_reported_and_repeated_shutdown_idempotent` — **PASS**.

### SEC-06 (LOW / Product Alignment) — Built-in dynamic gestures mapped to arbitrary media/volume commands by default
- **File:** `core/aircontrol2/gesture_registry.py`
- **Function:** `build_builtin_dynamic_gestures`
- **Lines:** 12–62
- **Change:** Changed `builtin_swipe_right`, `builtin_swipe_left`, and `builtin_circle_cw` defaults to `command_id="none"` (observe-only). `builtin_wave` retains `command_id="safe_park"`.
- **Note:** `core/aircontrol2/gesture_profile_manager.py` (`build_default_profiles`, lines 28–31) still sets `shortcut_tab_next` / `shortcut_undo` specifically on the opt-in `"productivity"` profile.

---

## 2. Independently Re-Verified Milestone 1.1 Invariants

| Module | File & Lines | Verified Invariant | Status |
|---|---|---|---|
| `models.py` | Lines 14–105 | `_SAFE_ID_RE`, `validate_safe_id`, `_finite_float`/`_finite_int` reject `bool`, `NaN`, `Inf`; `validate_feature_vector` enforces `EXPECTED_FEATURE_DIM = 24`; `validate_trajectory` enforces `2..128` points with consistent 2D/3D dimensionality. | **VERIFIED** |
| `gesture_trainer.py` | Lines 172–184 | Static leave-one-out validation computes `o_mean` and `o_std` strictly from `others = [vecs[j] for j in range(n) if j != idx]` — zero held-out data leakage. | **VERIFIED** |
| `gesture_safety.py` | Lines 79–88 | `set_mode()` validates `isinstance(mode, ExecutionMode)` and returns early when `_emergency_stopped and mode != ExecutionMode.PARKED`. | **VERIFIED** |
| `gesture_command_mapper.py` | Lines 52–72, 128–146 | `is_safe_url()` allows only `http`/`https`, non-empty host, no CRLF/tab/null/space, no userinfo, valid port. Non-`ExecutionMode` inputs are rejected and forced to `SUPPRESSED`, `executed=False`. | **VERIFIED** |
| `gesture_profile_manager.py` | Lines 93–141 | `export_profile()` refuses symlinks, requires `.json`, enforces `MAX_PROFILE_BYTES = 2 MB`, writes atomically via `.tmp` + `os.replace()`. `import_profile()` refuses symlinks and oversized files. `save_active_to_disk()` validates `profile_id` and `target.is_relative_to(base)`. | **VERIFIED** |
| `gesture_registry.py` | Lines 91–116 | `save()` deep-copies caller object, validates template, blocks unacknowledged `HIGH`/`CRITICAL` conflicts, and stores the copy so caller mutation cannot corrupt registry state. | **VERIFIED** |
| `static_gesture_recognizer.py` | Lines 72–77 | Rejects non-finite timestamps, `<21` landmarks, and backwards timestamps without corrupting hold/cooldown timers. | **VERIFIED** |
| `dynamic_gesture_recognizer.py` | Lines 65–70 | Rejects non-finite timestamps, `<21` landmarks, and non-monotonic timestamps (`<= _last_motion_ts`). | **VERIFIED** |
| `adaptive_tracking.py` | Lines 101–127 | Rejects non-finite/duplicate/backwards timestamps, incomplete or non-finite landmarks, and low-confidence frames; resets pointer filter on loss. | **VERIFIED** |
| `adaptive_filter.py` | Lines 60–81 | Rejects non-finite values/timestamps, keeps last output on `dt <= 0`, resets on stale gaps `> stale_reset_s`. | **VERIFIED** |
| `gui/gesture_studio.py` | Lines 618–636 | `_on_train()` calls `self.engine.registry.save(draft, acknowledge_conflicts=self._ack_chk.isChecked())` — never bypasses conflict detection. `closeEvent()` calls `self.engine.shutdown()`. | **VERIFIED** |
| `core/aircontrol2/__init__.py` | Lines 71–78 | `AirControl2Engine.shutdown()` resets recognizers/tracker, releases all inputs, and unregisters safety hooks idempotently. | **VERIFIED** |

---

## 3. Residual Limitations
- Physical Windows symlink creation may require Developer Mode/elevation; symlink checks are unit-tested on `load_all_from_disk()` logic and corrupt-JSON handling.
- `GestureSafetyController` cannot protect against code executing inside the same Python process with direct access to PyAutoGUI/Win32 APIs (in-process trust boundary).
- `MouseInteractionEngine` uses `ShadowMouseSink` only; physical desktop OS input dispatch is intentionally **not wired** in this milestone.
