# VISION / ULTRON — Phase 4 Safety, Consent, Audit & Stop Closure Report

**Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Runtime:** Windows 11 Home (`10.0.26300`), Python `3.13.17` (`py -3.13`)  
**Verdict:** **PASS** *(automated safety, consent, audit, stop, and browser-gate suites green; physical-hardware stop/voice/browser manual checks listed in Section 9 remain required before autonomous execution in Phase 5).*

---

## 1. Implemented Modules and Changes

| File | Change | Role |
|---|---|---|
| `core/ultron/safety.py` | **New** | Unified risk classifier (`allow` / `standard` / `firm` / `block`), wrong-window check, password/protected target refusal, camelCase-normalized & untruncated label checks, alias/order-normalized risky shortcuts, outbound `Enter` detection, `RUNS_CODE` executable detection, destructive file ops, shell/code exec risk, prompt-injection isolation, and secret/OTP/env/Luhn-card redaction. |
| `core/ultron/audit.py` | **New** | SQLite WAL rolling audit log (`memory/ultron_audit.db`, max `5,000` rows), thread-safe `threading.Lock`, strict forbidden-key stripping (`screenshot`, `clipboard`, `password`, `raw_html`, etc.), `safety.redact()` on all text fields, graceful DB error handling (`write_errors` counter; never disables safety), `atexit` clean close. |
| `core/ultron/stop.py` | **New** | Independent `StopController` (zero AirControl imports): double-Esc (`1.0 s`, rising-edge latched, automation-Esc quiet window), mouse takeover (`>40 px` Manhattan drift with automation-move suppression), dedicated `Ctrl+Alt+G` hotkey, immediate held-input release (`mouse_event` left/right/middle UP + `keybd_event` Shift/Ctrl/Alt/Win UP), cancel callbacks, `iter_until_stopped()` / `run_with_cancel()` daemon-thread stream decoupling, `input_arbitrator` + `screenact.set_halt_fn()` wiring. |
| `core/ultron/__init__.py` | Modified | Exported `safety`, `audit`, `stop` in `__all__`. |
| `core/confirm.py` | Modified | Backward-compatible two-tier consent (`standard` vs `firm`), `target_hash` binding, post-approval `revalidate` callback, `resolve_voice()` gating (blocks `firm` tier, open `room_mic=True`, stale/untimed `heard_at`), fail-closed unknown tier → `firm`, strict `accepted is True` check (silence/timeout/ambiguous strings never approve), audit integration. Preserves existing 2-arg `_show_cb(title, detail)` contract (`gui/window.py` untouched). |
| `actions/browser_control.py` | Modified | Added `_is_password_el()` (`type="password"` / `autocomplete="current-password"|"new-password"` refused unconditionally in `type_text`, `fill_form`, `smart_type`), `screenact.is_halted()` checks across interactive methods, `_check_browser_safety()` calling `safety.classify_action()` → `confirm.request()` with origin+path+query `expected_url` revalidation, and audit logging. Preserved `TOOL` schema (`14` identical keys) and native navigation (`go_to` / `search` / `new_tab`). |
| `tests/test_ultron_safety.py` | **New** | 8 tests covering classification, password block, untruncated labels, wrong window, combo normalization, outbound `Enter`, exec/file/shell risk, prompt injection, and redaction. |
| `tests/test_ultron_stop.py` | **New** | 7 tests covering zero AirControl dependency, double-Esc rising-edge & self-suppression, `Ctrl+Alt+G`, mouse takeover & self-move suppression, decoupled slow stream cancellation, `screenact` blocking, cancel callbacks & audit. |
| `tests/test_ultron_audit.py` | **New** | 4 tests covering schema/redaction/forbidden keys, rolling cap + concurrent 6-thread writes, default 5,000 cap, and DB error resilience. |
| `tests/test_ultron_confirm_browser.py` | **New** | 7 tests covering `firm` vs `standard` confirmation, voice/room-mic/stale/ambiguous rejection, timeout & stale revalidation, browser password refusal, risky-click URL-change rejection, halt check, and outbound `Enter`. |

No dependencies were installed. `config/api_keys.json` and AirControl (`core/gesture_controller.py`) were not modified. No Qt imports were added to `core/` or `actions/`.

---

## 2. Safety Classification Design (`core/ultron/safety.py`)

`classify_action(...) -> SafetyVerdict(level, reason, target_hash, flags, requires_ui_button)` evaluates context, target, action type, and impact — never trusting screen/OCR/browser text as instructions (`outcome.untrusted()` wrapper + `detect_prompt_injection()` advisory escalation only).

- **`block`** (unconditional refusal): typing/reading/extracting from OS-flagged `protected` controls, `input[type=password]`, or camelCase password/credential fields (`userPasswordField`, `apiKeyInput`, etc.).
- **`firm`** (`requires_ui_button=True`, voice approval rejected): financial/checkout/purchase/transfer actions; destructive/irreversible actions (`delete`, `wipe`, `format`, `uninstall`, `close account`, `rmtree`); outbound communication (`send`, `post`, `publish`, `reply`, `Enter`/`Ctrl+Enter`/`Alt+S` in chat/mail/comment contexts); `RUNS_CODE` executables (`.exe`, `.msi`, `.ps1`, `.bat`, `.cmd`, `.vbs`, `.js`, `.hta`, `.lnk`, `.reg`, etc.); critical shell patterns (`rm -rf`, `Remove-Item -Recurse`, `curl|bash`, `powershell -enc`, `Invoke-Expression`, `eval`/`exec`); high-impact combos (`alt+f4`, `shift+delete`, `ctrl+shift+delete`, `win+r`, `ctrl+alt+delete`); suspected prompt-injection text; typed payloads matching secret/token/OTP/card patterns.
- **`standard`**: wrong foreground window (`hwnd` or app mismatch), `close_tab`, state-changing combos (`ctrl+w`, `ctrl+q`, `win+l`, etc.), moderate shell/package commands, non-text input roles, permission/state labels (`allow`, `grant`, `install`, `update`, `sign out`, `save as`).
- **`allow`**: benign read, scroll, navigation, or focus/typing in non-sensitive non-outbound fields.

Full, untruncated `target_name` and `under_words` are scanned so benign prefixes (e.g., `"Next step..."`) never mask risky suffixes (`"...Place Order"`). Key combos normalize aliases (`control`→`ctrl`, `option`→`alt`, `del`→`delete`, `return`→`enter`) and sort modifiers canonically before lookup.

---

## 3. Consent and Approval Behavior (`core/confirm.py`)

- Existing callers (`request(key, title, detail, run)` and 2-arg `_show_cb(title, detail)`) remain 100% compatible.
- **Two tiers:**
  - `standard`: HUD banner; accepts HUD `CONFIRM` or private, fresh voice approval (`source="voice"`, `room_mic=False`, `heard_at >= p.at`).
  - `firm`: banner title prefixed with `[FIRM] `; **HUD `CONFIRM` button only** — voice approval is always refused and leaves the banner pending.
- **Fail-closed guarantees:**
  - Unknown tier defaults to `firm`.
  - Only strict boolean `accepted is True` approves (silence, timeout after `90.0 s`, `None`, or truthy strings like `"yes"` fail closed).
  - Binding digest (`target_hash`) and `revalidate()` callback run before executing `p.run()`; mismatched hash or `False`/exception aborts as `stale_rejected`.
  - Banner is only hidden when the pending entry is actually resolved/cleared.
  - All outcomes (`pending`, `approved_ui`, `approved_voice`, `voice_rejected_*`, `cancelled`, `expired`, `stale_rejected`, `superseded`) are recorded to `core/ultron/audit.py` without raw sensitive payloads.

---

## 4. Emergency-Stop Architecture & Measured Latency (`core/ultron/stop.py`)

- **Three independent triggers** (zero AirControl imports):
  1. **Double-Esc** (`GetAsyncKeyState(0x1B) & 0x8000`, rising-edge latched within `1.0 s`, suppressed during `note_automation_esc()`).
  2. **Mouse takeover** (Manhattan drift `>40 px` while `automation_active=True`, suppressed via `mark_automation_pos()` so ULTRON's own moves do not self-trigger).
  3. **Dedicated `Ctrl+Alt+G`** (`GetAsyncKeyState`, rising-edge latched, independent of frozen AirControl).
- **Immediate cleanup order on `trigger()`:** set `stop_event` → release mouse buttons (L/R/M) & modifier keys (Shift/Ctrl/Alt/LWin/RWin) → measure `last_stop_latency_ms` → run registered cancel callbacks → broadcast `input_arbitrator.trigger_emergency_stop()` (recursion-guarded) → record audit event.
- **Non-blocking cancellation:** `iter_until_stopped()` and `run_with_cancel()` run blocking model/stream calls on daemon threads so stop checks never wait on network I/O.
- **Measured benchmarks** (`py -3.13 scratch/bench_phase4.py`, Windows 11 Build 26300):

| Metric | Samples | p50 | p95 | Max / Mean | Target |
|---|---:|---:|---:|---:|---|
| `SAFETY_CLASSIFY_MS` | 500 | `0.0570 ms` | `0.1214 ms` | mean `0.0688 ms` | lightweight |
| `AUDIT_RECORD_MS` (incl. redaction + SQLite WAL commit) | 300 | `0.648 ms` | `0.944 ms` | mean `0.670 ms` | low overhead |
| `STOP_TRIGGER_MOCK_MS` (event + mock release) | 100 | `0.0050 ms` | `0.0130 ms` | max `0.0230 ms` | `<100 ms` |
| `STOP_TRIGGER_WIN_MS` (event + real Win32 `mouse_event`/`keybd_event` UP) | 50 | `9.795 ms` | `27.794 ms` | max `38.504 ms` | `<100 ms` |
| `STOP_POLL2REL_WIN_MS` (synthetic Esc poll + real Win32 release) | 50 | `9.916 ms` | `18.334 ms` | max `26.759 ms` | `<100 ms` |

Adding the worst-case `25 ms` background poll interval (`DEFAULT_POLL_S = 0.025`), estimated end-to-end software trigger-to-release latency is `~22 ms p50` / `~43 ms p95` (`~52 ms max`), meeting the `<100 ms` target in software. **Note:** this does not replace physical-keyboard/mouse hardware testing (see Section 9).

---

## 5. Audit Schema & Redaction Verification (`core/ultron/audit.py`)

- **Path:** `memory/ultron_audit.db` (SQLite WAL, `synchronous=NORMAL`, `busy_timeout=2000`, `max_rows=5,000`).
- **Schema (`audit_events`):** `id`, `ts`, `mode`, `session_id`, `action_type`, `origin`, `safety_level`, `confirm_tier`, `confirm_outcome`, `target_summary`, `redacted_args`, `outcome`, `latency_ms`, `error`, indexed on `ts`.
- **Redaction verified:**
  - Strips forbidden keys (`screenshot`, `image`, `frame`, `pixels`, `clipboard`, `raw_html`, `html`, `dom_dump`, `password`, `passwd`, `pwd`, `secret`, `token`, `api_key`, `otp`, `cvv`, `cvc`, `pin`, `card_number`, `ssn`, etc.) → `[OMITTED]`.
  - Scrubs raw `bytes` values → `[OMITTED_BYTES:N]`.
  - Redacts env secret values (`>=8 chars`), PEM blocks, JWTs, Bearer tokens, API prefixes (`sk-`, `rk-`, `pk_live_`, `nvapi-`, `ghp_`, `github_pat_`, `AKIA`, `AIza`, `xox*`, Telegram bot token), labeled secrets (`password`, `token`, `secret`, `api_key`, `pin`, `cvv`, etc.), OTP codes, and Luhn-checked 13–19 digit payment cards.
- **Defect caught & fixed during Phase 4 testing:** bare `token=...` was initially missed by `_LABELED_SECRET_RE`; fixed to include `token|api_token|bearer_token` and verified passing.
- **Live DB check:** `memory/ultron_audit.db` contains `25` rows, `0` write errors, all redacted.

---

## 6. Browser Safety Integration (`actions/browser_control.py`)

- `screenact.is_halted()` checked before every interactive action (`click`, `smart_click`, `type_text`, `smart_type`, `fill_form`, `press`, `close_tab`, `scroll`).
- `_is_password_el()` inspects `type="password"` and `autocomplete="current-password"|"new-password"` in `type_text`, `smart_type`, and per-field in `fill_form`, refusing unconditionally.
- `_check_browser_safety()` classifies mutating actions using `safety.classify_action()` with page URL (fragment stripped) and accessible element label (`is_untrusted_source=True` so page text can only raise scrutiny).
- Risky actions park behind `core.confirm.request()` with `target_hash` and `_revalidate()` verifying both `not screenact.is_halted()` and unchanged `origin+path+query` URL before executing.
- `TOOL` schema verified unchanged (`14` keys: `action`, `amount`, `browser`, `clear_first`, `description`, `direction`, `engine`, `incognito`, `key`, `path`, `query`, `selector`, `text`, `url`).

---

## 7. Regression Test Results (`py -3.13`)

| Command | Result | Exit |
|---|---|---:|
| `py -3.13 -m unittest tests.test_ultron_safety tests.test_ultron_stop tests.test_ultron_audit tests.test_ultron_confirm_browser tests.test_ultron_dsl tests.test_ultron_fastpath tests.test_ultron_perception tests.test_ultron_verify tests.test_phase2_foundation tests.test_security` | **121 / 121 passed** (`6.638 s`, 0 warnings from `sqlite3`) | `0` |
| `py -3.13 -m providers._tests` | **99 / 99 passed** *(simulated `httpx.ConnectError` traceback expected in failure-path test)* | `0` |
| **Core combined** | **220 / 220 passed** | **`0`** |
| AirControl (`tests.test_aircontrol`, frozen, unmodified since Phase 2B) | *41 / 42 last recorded in Phase 2B (pre-existing environmental `test_controller_actuation_and_cleanup`)* | — |

### Initial Phase 4 run issues fixed before final green run
1. `core/ultron/safety.py`: `_LABELED_SECRET_RE` missed bare `token=...` (fixed — real redaction gap).
2. `core/ultron/audit.py`: added `atexit.register(self.close)` to eliminate SQLite `ResourceWarning`.
3. `tests/test_ultron_stop.py`: two tests mixed synthetic `now=1.0..3.0` with real `time.monotonic()` suppression timestamps (updated to `base = time.monotonic()`).
4. `tests/test_ultron_confirm_browser.py`: ambiguous `"yes"` intentionally cancelled and cleared `_pending`; test updated to assert fail-closed clear and re-issue for the happy voice test.

---

## 8. Security Findings and Remaining Risks

- **Differential check (Phase 4 vs prior code):**
  - No fail-open defaults introduced (`confirm` unknown tier → `firm`; missing `_show_cb` → refuse; ambiguous approval → fail closed; DB failure → log & continue enforcing safety).
  - No AirControl imports or dependencies in `core/ultron/` (`stop.py` verified via test).
  - Password/credential refusal remains unconditional in both `screenact.py` and `browser_control.py`.
- **Remaining architectural/operational risks (non-blocking for Phase 4, track in Phase 5):**
  1. `StopController` is not yet auto-started by `main.py` — Phase 5's execution loop must call `stop.get_stop_controller().attach()` / `start_watching()` / `reset()` per autonomous run.
  2. `browser_control.py`'s `get_text` still returns raw page text to preserve existing tool contract; Phase 5's autonomous loop MUST wrap browser `get_text` / OCR output with `safety.wrap_untrusted()` before feeding it to a planner model.
  3. Revalidation in `browser_control.py` checks `origin+path+query` equality; a dynamic SPA replacing a button label without changing URL should also re-verify the target element's text/role before clicking (planned with Phase 5's unified executor).
  4. `memory/ultron_audit.db` is created in plaintext SQLite; while strictly redacted, local OS user ACLs protect the file (do not sync `memory/` to public storage).
  5. `GetAsyncKeyState` polling does not intercept UAC/secure-desktop windows (`Ctrl+Alt+Delete` or elevated installers when non-elevated).

---

## 9. Manual Tests Still Required (Physical Hardware / Live UI)

Automated tests used synthetic key states, fake Playwright pages, and mocked UI callbacks. The following require human verification on the real desktop before enabling autonomous loops in Phase 5:

1. **Physical Double-Esc** while `screenact` is typing a long paragraph and during a slow `drag()`. Verify immediate release of mouse button and modifiers.
2. **Physical `Ctrl+Alt+G`** emergency stop with AirControl disabled/not imported.
3. **Physical Mouse Takeover** (`>40 px` hand movement) during an active cursor move, verifying no false trigger during automation moves.
4. **Live HUD `[FIRM]` banner** in `gui/window.py`: verify `CONFIRM` executes, `CANCEL` aborts, and speaking "yes" does NOT approve a `firm` action.
5. **Real Playwright checkout/login page**: confirm `input[type=password]` is refused and navigating/redirecting mid-confirmation cancels the pending click.
6. **Elevated/UAC window boundary**: verify `StopController` fails gracefully and user keeps physical control.

---

## 10. Verdict

**PASS.**

All Phase 4 deliverables (`safety.py`, `audit.py`, `stop.py`, tiered `confirm.py`, `browser_control.py` safety gating, focused unit tests, and benchmarks) are implemented, verified with **220 / 220 core tests passing (`exit 0`)**, and respect all Phase 4 scope boundaries.

**Stopped after Phase 4 as instructed. Awaiting explicit approval before beginning Phase 5.**
