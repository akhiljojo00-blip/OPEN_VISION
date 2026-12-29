# VISION — Phase 6B Differential Security Review

**Date:** 2026-12-24  
**Skills Applied:** `differential-review`, `insecure-defaults`, `supply-chain-risk-auditor` (read-only judgment; no new installs)

---

## 1. Security Boundaries Reviewed

1. **Legacy JARVIS vs ULTRON parity (`F6A-03`, `F6A-14`):**
   - `actions/computer_control.py` now gates `type`, `smart_type`, `click`, `left_click`, `double_click`, `right_click`, `drag`, `hotkey`, `press`, `paste`, `clear_field`, and `screen_click` through `_cc_safety_gate()` → `safety.classify_action()` → `confirm.request()` (with foreground `hwnd` revalidation) → `audit.get_audit_log()`.
   - Removed raw `params` logging from `computer_control.py` stdout (`print(f"[ComputerControl] ▶ {action}")`), closing a potential plaintext secret leak to terminal logs.
   - Fixed `screen_click` unconditionally reporting `"Clicked ..."` even when `_click()` returned a refusal.
   - `fastpath.execute()` audits once (`record_audit=True`) whether called standalone or through `ExecutionEngine`.

2. **Confirmation concurrency & anti-forgery (`F6A-07`, `F6A-10`):**
   - Replaced single-slot overwrite in `core/confirm.py` with a serialized FIFO queue carrying per-request `request_id`. Concurrent calls return `"queued ... (position #N)"` instead of dropping earlier approvals.
   - `firm` tier remains HUD-button-only; voice approval rejected for `firm`, `room_mic=True`, and stale/untimed utterances.
   - `type ... submit` in `loop.py` now invokes `confirm.request()` with `hwnd` revalidation and checks `screenact.press("enter").ok`.

3. **Non-bypass & stop propagation (`F6A-01`, `F6A-02`, `F6A-04`, `F6A-09`, `F6A-12`):**
   - `StopController` ref-counted watcher starts inside `ExecutionEngine.run()` and stops cleanly in `finally:`.
   - `redirect()` waits (bounded) on `_active_done_ev` before resetting `StopController`, preventing brief clearing of `screenact.is_halted()`.
   - `_target_identities()` tracks `tgt:<label>`, `eid:<id>`, and `pos:<grid>` across verbs so switching `click` ↔ `point` ↔ `type` cannot evade `_blocked_keys`.
   - `screenact.focus_app()` and mid-`hover()` honor `is_halted()`.
   - `ModelRouter.stream_async_provider()` uses `loop.call_soon_threadsafe(task.cancel)` + `ait.aclose()` to abort active streaming tasks immediately (`<1 ms` in local mock test).

4. **Untrusted context & secret redaction (`F6A-13`):**
   - `_build_untrusted_context()` applies `safety.redact()` to `app`, `title`, non-protected UIA labels, OCR text, browser text, and mark descriptions **inside** `safety.wrap_untrusted()` markers, preserving `[PROTECTED]` masking.

5. **Credential & provider security:**
   - DPAPI fail-closed encryption (`memory/config_manager.py`) unchanged.
   - Zero credentials added, logged, or stored in `model_select.py`.
   - All five provider URLs use HTTPS with default TLS verification; zero `verify=False` or `shell=True`.
   - `F6B-NEW-01` (LOW): `providers._tests.py:988` re-saved `config/api_keys.json` via DPAPI during test execution (fresh salt changed file SHA-256; all 13 keys, Gemini key length `53`, and `engine_mode=gemini` verified intact). Recommend isolating `CONFIG_FILE` in `providers._tests.py` in a follow-up test cleanup.

6. **Supply-chain note (`F6A-17`):**
   - Zero packages installed or upgraded. `gh` remains unauthenticated and `uv` is not installed, so automated PyPI advisory collection via `supply-chain-risk-auditor/scripts/collect.py` was not run. Existing unpinned packages (`yt-dlp`, `pyautogui`, `pyperclip`, `pywinauto`, etc.) remain a documented supply-chain hardening opportunity.

---

## 2. Adversarial Check Summary

- **Can model prose or leaked `<tool_call>` execute?** No (`dsl.StreamSplitter` mutes remainder on leak).
- **Can trailing EOF DSL command bypass verification/audit?** No (`F6A-06` closed via shared `_process_command()`).
- **Can `click` refusal be bypassed by `point` or `vision_fallback`?** No (`F6A-09` cross-verb identity + `build_mark_map` protected filter).
- **Can legacy `computer_control` run `shift+delete` silently?** No (`F6A-03` closed via `_cc_safety_gate`).
- **Can a second tool call silently erase an active `firm` confirmation banner?** No (`F6A-10` FIFO queue).
- **Can `manual_hardware_verified` accidentally flip to `True`?** No (default `False`, untouched).

---

## 3. Residual Risks

1. Physical-hardware stop/voice/HUD/UAC checks (`F6A-18`) remain untested on real hardware.
2. Live cloud provider TLS/SSE/usage/rate-limit behavior across xAI, OpenRouter, NVIDIA NIM, and Hugging Face remains unverified until user keys are configured and authorized.
3. Regex redaction (`safety.redact()`) cannot catch arbitrary unlabeled personal prose shown on screen.
4. `GetAsyncKeyState` cannot intercept elevated/UAC secure-desktop prompts when running non-elevated.
