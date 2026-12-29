# VISION — Phase 6A Test Evidence & Limitations

**Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Mode:** Strictly non-mutating read-only verification

---

## 1. Commands Executed in Phase 6A

| Command | Result | Exit | Notes |
|---|---|---:|---|
| `py -3.13 -V` | `Python 3.13.17` | `0` | Target interpreter confirmed |
| `Get-FileHash memory\ultron_audit.db -Algorithm SHA256` (before & after) | `2C93C2320AC240F6D72A56248DEE485E69A168B931422E0B00D4FC811A3814C8` | `0` | Byte-identical before and after tests |
| `py -3.13 -m unittest tests.test_ultron_dsl tests.test_ultron_fastpath tests.test_ultron_verify tests.test_ultron_safety tests.test_ultron_router tests.test_ultron_vision_fallback tests.test_ultron_audit tests.test_ultron_stop` | **46 / 46 passed** (`0.690 s`) | `0` | Strictly isolated / temp-DB suites only |
| `py -3.13 -c "import importlib; [importlib.import_module(m) for m in [...]]"` (16 modules) | `IMPORTS_OK` | `0` | Zero circular import errors |
| `gh auth status` | Not logged in | `1` | Expected; noted for supply-chain audit (`F6A-17`) |

---

## 2. Suites Intentionally NOT Run in Phase 6A (Read-Only Preservation)

| Suite / Tool | Reason NOT RUN | Prior Historical Evidence |
|---|---|---|
| `tests.test_ultron_confirm_browser` | Calls `core.confirm` / `actions.browser_control` which write to `memory/ultron_audit.db`. | Phase 5: passed within 135/135 (`exit 0`). |
| `tests.test_ultron_loop` | `test_spa_same_url_element_swap_rejected_after_confirmation` calls `bc.browser_control()` → writes to `memory/ultron_audit.db`. | Phase 5: 7/7 passed within 135/135 (`exit 0`). |
| `tests.test_phase2_foundation`, `tests.test_security`, `tests.test_ultron_perception` | Skipped to avoid creating temp OCR worker subprocesses or touching shared test fixtures during strict read-only audit. | Phase 5: passed within 135/135 (`exit 0`). |
| `providers._tests` | Not re-run; no provider files modified since Phase 5 run. | Phase 5: 99/99 passed (`exit 0`). |
| `tests.test_aircontrol` | Frozen experimental subsystem; unmodified since Phase 2B. | Phase 2B: 41/42 (`test_controller_actuation_and_cleanup` pre-existing environmental failure). |
| `supply-chain-risk-auditor/scripts/collect.py` | Requires `uv` (not installed), authenticated `gh` (not logged in), and external network queries; Phase 6A prohibits installs/external mutations. | Not yet run (`F6A-17`). |
| Live desktop / cloud LLM benchmarks | May trigger real desktop actions or consume API quota without explicit authorization. | Not run (`F6A-18`). |

---

## 3. Physical Hardware Checks Still Outstanding (`F6A-18`)

None of the following have been executed by a human on physical hardware; automated mocks do **not** satisfy these checks:

1. Physical double-Esc during active typing and slow `drag()` (verify held button/modifier release).
2. Physical `Ctrl+Alt+G` stop with AirControl disabled/not imported.
3. Physical mouse takeover (`>40 px` hand movement) during automation cursor moves (no false self-trigger).
4. Live HUD `[FIRM]` banner click/cancel and voice approval rejection.
5. Real Playwright login/checkout page: `input[type=password]` refusal, redirect cancellation, and dynamic SPA button-text swap rejection.
6. UAC / elevated-window boundary behavior (non-elevated process).
7. Live end-to-end streaming TTFT and task completion benchmarks across the 5 target providers.

---

## 4. Benchmark Methodology Note

All Phase 2–5 latencies cited in `PHASE6A_FULL_SYSTEM_AUDIT_REPORT.md` are historical measurements from Windows 11 Build 26300 (i5-13420H, 16 GB RAM, RTX 2050 4 GB VRAM). Local perception/actuation/stop numbers (`capture`, `UIA`, `WinOcrWorker`, `FASTPATH_MATCH`, `SAFETY_CLASSIFY`, `AUDIT_RECORD`, Win32 `mouse_event`/`keybd_event` UP) were measured against real local OS APIs. Phase 5 multi-step task durations used a **simulated planner stream** and do **not** represent cloud LLM TTFT.
