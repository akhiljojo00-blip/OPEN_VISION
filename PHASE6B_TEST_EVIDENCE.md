# VISION — Phase 6B Test Evidence & Benchmarks

**Date:** 2026-12-24  
**Python:** `py -3.13` (`Python 3.13.17`)  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`

---

## 1. Automated Test Runs

| Command | Suites | Passed | Failed | Errors | Skipped | Exit | Runtime |
|---|---|---:|---:|---:|---:|---:|---:|
| `py -3.13 scratch/run_isolated_p6b.py` | 14 suites (`test_phase6b_remediation`, `test_ultron_{router,vision_fallback,loop,safety,stop,audit,confirm_browser,dsl,fastpath,perception,verify}`, `test_phase2_foundation`, `test_security`) with temp-isolated `AuditLog` | **148** | 0 | 0 | 0 | **0** | `6.890 s` (`7.493 s` total) |
| `py -3.13 -m providers._tests` | Full provider suite | **99** | 0 | 0 | 0 *(2 piper skip notes printed inline)* | **0** | ~10 s |
| **Combined Core + Providers** | **15 suites** | **247** | **0** | **0** | **0** | **0** | — |
| `tests.test_aircontrol` (frozen, unmodified) | Not re-run in 6B | *(41/42 last run in Phase 2B)* | — | — | — | — | Pre-existing environmental failure |

*(Expected stderr during `providers._tests` includes simulated `httpx.ConnectError` failure-path test; expected stderr during `test_security` includes simulated DPAPI error & blocked-command warnings.)*

### Initial 6B Test Fix
On the first run of `run_isolated_p6b.py`, `147 / 148` passed; `test_f6a11_detects_new_dialog_and_window_change` expected `dialogs_detected == 1`, whereas `verify.detect_new_dialogs()` accurately reported `2` (one `ROLE_DIALOG` element + one new top-level window title). Updated the test assertion and confirmed both labels appear in the planner prompt; re-ran `148 / 148` passing (`exit 0`).

---

## 2. File Integrity Verification

| File | Before SHA-256 | After SHA-256 | Status |
|---|---|---|---|
| `main.py` | `EA9CECC0...1686D057` | `EA9CECC0...1686D057` | Byte-identical |
| `core/gesture_controller.py` | `9FFD634D...8CD04421` | `9FFD634D...8CD04421` | Byte-identical |
| `memory/ultron_audit.db` | `2C93C232...1A3814C8` | `2C93C232...1A3814C8` | Byte-identical |
| `ui.py.bak` | `C76CEE3D...B2FC47C4` | `C76CEE3D...B2FC47C4` | Byte-identical |
| `gui/window.py.bak` | `A92F6AE7...99561A254` | `A92F6AE7...99561A254` | Byte-identical |
| `LICENSE` | `46089D78...D7458E6F` | `46089D78...D7458E6F` | Byte-identical |
| `config/api_keys.json` & `.bak` | `062C3FF7...AF9A1C82` | `6F5727F0...16F01FA8` | Re-encrypted by existing `providers._tests.py:988` (`F6B-NEW-01`); all 13 keys, `has_gemini_key=True`, `len=53`, `engine_mode=gemini` verified intact |

Boundary checks: `qt_in_ultron=False`, `aircontrol_in_ultron=False`, `browser_keys=14`, `cc_keys=17`.

---

## 3. Performance Measurements (Mock vs Real OS)

| Metric | Category | Samples | p50 | p95 | Max | Target |
|---|---|---:|---:|---:|---:|---|
| `FASTPATH_MATCH_MS` | Real local code | 400 | `0.0139 ms` | `0.0206 ms` | — | instant |
| `SAFETY_CLASSIFY_MS` | Real local code | 400 | `0.0189 ms` | `0.0553 ms` | — | lightweight |
| `AUDIT_RECORD_MS` | Real SQLite WAL | 250 | `0.233 ms` | `0.395 ms` | — | low overhead |
| `STOP_WIN32_MS` | Real Win32 UP release | 40 | `4.311 ms` | `4.955 ms` | `12.956 ms` | `<100 ms` |
| `STREAM_CANCEL_MS` | Real `asyncio.Task` cancel on blocked mock SSE | 15 | `0.000 ms` | `0.000 ms` | `0.000 ms` | `<200 ms` |

Historical Phase 2–5 local baselines (unchanged): capture RGB→JPEG `87.6 ms`, UIA Chrome `292.9 ms` p50, resident `WinOcrWorker` `80.2 ms` warm p50. **No live cloud provider latency tests were executed in Phase 6B.**

---

## 4. Physical / Live Tests Still Pending (`F6A-18`)

1. Physical double-Esc during real typing and slow `drag()`.
2. Physical `Ctrl+Alt+G` with AirControl disabled.
3. Physical mouse takeover (`>40 px`) with no self-trigger on automation moves.
4. Live HUD `[FIRM]` banner click/cancel, FIFO queue promotion UX, and voice rejection.
5. Real Playwright checkout/login: `input[type=password]` refusal, URL redirect cancellation, SPA element-swap rejection.
6. UAC / elevated-window boundary behavior.
7. Live end-to-end streaming TTFT & cost benchmark across configured providers.
