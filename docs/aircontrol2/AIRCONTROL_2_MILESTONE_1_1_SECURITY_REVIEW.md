# VISION AirControl 2.0 — Milestone 1.1 Security Review

## Verified Execution-Boundary Invariants
1. **Shadow-only dispatch boundary:** `GestureCommandMapper.authorize_and_simulate()` sets `result.executed = False` unconditionally at entry and rejects any non-`ExecutionMode` value.
2. **Mode lockout:** `TRAINING` and `PARKED` cannot authorize commands (`authorized=False`, `executed=False`).
3. **Emergency stop integrity:** `GestureSafetyController.trigger_emergency_stop()` sets `_emergency_stopped = True` and `_mode = ExecutionMode.PARKED` **before** calling release callbacks. `set_mode()` cannot silently clear an active emergency stop.
4. **ULTRON preemption:** Registered under `input_arbitrator.OWNER_AIRCONTROL`; ULTRON acquisition immediately releases held buttons/modifiers and parks AirControl 2.0.
5. **URL validation:** `is_safe_url()` permits only `http`/`https` with valid hostname, valid numeric port, no userinfo, no whitespace, and no control characters.
6. **Confirmation gate:** Sensitive commands (`vision_lock_screen`) default to `SUPPRESSED` with `requires_confirmation=True` unless an explicit confirmation callback returns `True`.
7. **Profile import/export safety:** Versioned schema (`2.x`), safe ID regex preventing traversal, exact vector/trajectory validation, finite-number enforcement, 2 MB cap, symlink refusal, and atomic `.tmp` replacement.
8. **Conflict gate honesty:** `GestureStudioWidget._on_train()` no longer passes `acknowledge_conflicts=True` automatically.

## Preserved Repository Safety Settings
- `ultron_enabled=False` (unchanged)
- `manual_hardware_verified=False` (unchanged)
- No arbitrary Python, shell, or subprocess execution paths exist in `core/aircontrol2/`.
- No raw webcam video is persisted.
