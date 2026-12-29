# VISION — PHASE 3: FAST PERCEPTION & DETERMINISTIC EXECUTION
## Implementation Report

**Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Runtime:** `py -3.13` → Python `3.13.17`  
**New Dependencies Installed:** **None** (uses existing `PyQt6`-free stdlib + `numpy`, `PIL`, `comtypes`/`pywinauto`, and built-in Windows 11 `Windows.Media.Ocr` via PowerShell 5.1).  
**Scope Compliance:** No Phase 4 work started. No edits to `main.py`, `ui.py`, `gui/`, `providers/`, `config/`, `memory/`, `actions/browser_control.py`, or any AirControl file.

---

## 1. Implemented Modules & Integration Points

| File | Purpose | Existing Infrastructure Reused |
|---|---|---|
| `core/ultron/__init__.py` | Package marker exporting `dsl`, `fastpath`, `perception`, `verify`. Zero Qt imports. | — |
| `core/ultron/dsl.py` | Minimal 9-verb typed DSL (`open`, `click`, `point`, `type`, `press`, `scroll`, `wait`, `say`, `done`), `parse_line()`, `StreamSplitter`, `iter_stream()`. Supports multiline quoted `type`, buffers incomplete lines, separates prose from commands, rejects malformed commands, blocks unsafe URI schemes / shell metacharacters, mutes leaked `<tool_call>` / `<function_calls>` markup. | Matches `core/screenact.py` key vocabulary and `actions/browser_control.py` HTTP/HTTPS scheme policy. |
| `core/ultron/fastpath.py` | Deterministic zero-LLM matcher & executor (`match()`, `execute()`, `try_dispatch()`). Strictly anchored (`fullmatch`) so keywords inside prose never fire. Handles app launch, scroll, tab/window switching, navigation, media, and volume. `close_tab` marked `requires_confirm=True`. | Reuses `actions/open_app.py`, `actions/computer_settings.py`, `core/appidentity.py`, `core/screenact.py`, `core/input_arbitrator.py`. |
| `core/ultron/_win_ocr_worker.ps1` | Persistent Windows PowerShell 5.1 JSON-lines sidecar loading `Windows.Media.Ocr.OcrEngine` once per process and returning word-level bounding boxes in image pixels. | Built-in OS WinRT OCR (zero pip packages). |
| `core/ultron/perception.py` | `TimedUiaWorker` (single COM-initialized daemon thread with `timeout_s`, prevents hung `BuildUpdatedCache` from stalling callers — resolves Phase 2B deferred `F-04` timeout risk), `WinOcrWorker` (resident OCR worker with graceful unavailable fallback, temp-file cleanup, `atexit` shutdown), and `Snapshotter` (speculative `kick()`, single-use `take()`, parallel UIA + direct capture, `DEDUP_MS=200` reuse, `64×40` thumbnail). | Reuses `core/screenview.py` (`look`, `capture`, `_foreground`) and `core/ultron/verify.py` (`gray_thumb`). |
| `core/ultron/verify.py` | `gray_thumb()` (`64×40` uint8 grayscale), `thumb_diff()`, `screen_changed()`, `settle_signature()` (digit-masked + 16 px grid snap), `wait_for_settle()` (dual thresholds, `give_up_ms=650`, `halt_fn` support), `detect_window_change()`, `detect_new_dialogs()`, `revalidate_element()` (drift, disabled, role-change, missing checks). | Reuses `core/appidentity.py` (`fold`) and `core/screenview.py` (`Element`, `View`, `ROLE_DIALOG`). |

### New Test Suites
- `tests/test_ultron_dsl.py` (7 tests)
- `tests/test_ultron_fastpath.py` (6 tests)
- `tests/test_ultron_perception.py` (5 tests)
- `tests/test_ultron_verify.py` (7 tests)

---

## 2. Architecture Changes

```text
core/ultron/
├── __init__.py
├── dsl.py                  Typed DSL + streaming prose/command splitter
├── fastpath.py             Deterministic handlers (no LLM, lease + halt gated)
├── _win_ocr_worker.ps1     Resident PowerShell 5.1 Windows.Media.Ocr sidecar
├── perception.py           TimedUiaWorker + WinOcrWorker + parallel Snapshotter
└── verify.py               64x40 diff + settle watcher + dialogs + stale revalidation
```

- **Zero side effects on Mode 1 JARVIS:** Existing `main.py` voice loop, typed command flow, Gemini Live, and `providers/` are completely unmodified.
- **No parallel control or safety systems:** All actuation in `fastpath.py` routes directly through `core/screenact.py`, `actions/open_app.py`, `actions/computer_settings.py`, and `core/input_arbitrator.py`.
- **Clean COM isolation:** `TimedUiaWorker` initializes COM once (`CoInitialize()` / `CoUninitialize()`) on a dedicated daemon thread and refuses queue pile-ups if a frozen window stalls `BuildUpdatedCache`.

---

## 3. Tests & Regression Results (`py -3.13`)

| Suite | Exact Command | Tests | Passed | Failed | Exit Code |
|---|---|---:|---:|---:|---:|
| Phase 3 DSL | `py -3.13 -m unittest tests.test_ultron_dsl tests.test_ultron_fastpath tests.test_ultron_perception tests.test_ultron_verify tests.test_phase2_foundation tests.test_security -v` | 7 | 7 | 0 | `0` |
| Phase 3 Fastpath | *(same command above)* | 6 | 6 | 0 | `0` |
| Phase 3 Perception | *(same command above)* | 5 | 5 | 0 | `0` |
| Phase 3 Verify | *(same command above)* | 7 | 7 | 0 | `0` |
| Phase 2 / 2B Foundation | *(same command above)* | 18 | 18 | 0 | `0` |
| Security Suite | *(same command above — 95 combined in `5.293 s`)* | 52 | 52 | 0 | `0` |
| Provider Suite | `py -3.13 -m providers._tests` | 99 | 99 | 0 | `0` |
| **Core Combined Total** | **Phase 3 + Phase 2/2B + Security + Providers** | **194** | **194** | **0** | **`0`** |

- **AirControl (frozen experimental):** Unmodified and not re-run in Phase 3 (previously recorded in Phase 2B: `41/42`, sole pre-existing environmental self-guard failure `test_controller_actuation_and_cleanup`).

---

## 4. Performance Benchmarks (Live on Windows 11 Build `26300`, `py -3.13`)

| Benchmark | Samples | Cold | Warm p50 | Warm p95 | Errors / Fails | Comparison vs Baseline |
|---|---:|---:|---:|---:|---|---|
| **Fastpath `match()`** | 600 | — | **11.8 µs** | **23.2 µs** | 0 | Skips ~600–2,500 ms LLM round-trip |
| **DSL `parse_line()`** | 600 | — | **7.3 µs** | **11.6 µs** | 0 | Negligible streaming overhead |
| **1080p `gray_thumb()`×2 + `thumb_diff()`** | 100 | — | **11.07 ms** | **13.51 ms** | 0 | ~5.5 ms/frame |
| **Resident `WinOcrWorker`** (`en-GB`, 640×180, 10 words) | 1 cold + 8 warm | `746.0 ms` start + `557.9 ms` 1st OCR | **80.2 ms** | **112.7 ms** | `0 / 8` fails | Exact text match (`VISION Phase 3 OCR Test 12345\nSave Changes Cancel Submit`); ~16× faster warm vs cold-spawned PS per call |
| **Chrome UIA `_scan_windows_cached` (post-F-04)** | 1 cold + 10 warm | `766.9 ms` | **292.9 ms** | **299.7 ms** | 0 (`88` els) | `+44 ms` vs Phase 2A `248.9 ms` to exclude `30045` from bulk cache; still **8.66× faster** than BFS `2,535.6 ms` |
| **Parallel `Snapshotter.read_now()`** | 1 cold + 6 warm | `129.2 ms` (`uia=92.4`, `cap=128.0`) | **62.1 ms** (`cap=61.2`, `uia=2.9`) | **71.0 ms** | `0` timeouts | UIA and capture run concurrently (cold saved ~92 ms vs sequential) |

*Note on `Snapshotter` warm `uia_p50=2.9 ms`:* The active foreground window during the automated run was `Antigravity.exe` (own ancestor window, hitting `screenview`'s fast self-skip path). Live multi-control Chrome UIA latency is reported separately above (`292.9 ms` p50).

---

## 5. Security Review of Phase 3 Code

- **DSL injection / markup leaks:** Rejects `file://`, `javascript:`, `data:`, `vbscript:`, `ms-msdt:`, `shell:`, `cmd:`, `powershell:`, and `[;&|\`$><\r\n]` in `open` targets. Strict key token allowlist (max 4 tokens). Unclosed multiline `type "..."` quotes are **rejected**, never typed. `<tool_call>` / `<function_calls>` / `<invoke name=` immediately mute the remainder of the stream.
- **Fastpath safety:** Strict full-sentence matching prevents accidental execution from prose. Compound instructions (`"open Chrome and go to YouTube"`) and bare domains fall back cleanly. `close_tab` requires confirmation (`requires_confirm=True`). Acquires `input_arbitrator` lease and checks `screenact.is_halted()` before dispatching. Zero unrestricted shell execution.
- **OCR sidecar hygiene:** Uses fixed script path (`_win_ocr_worker.ps1`), JSON-lines over stdin/stdout (no command-line interpolation), `CREATE_NO_WINDOW`, temp PNG deleted in `finally`, clean `quit` + `terminate()` on `close()`/`atexit`.
- **Honest verification:** `wait_for_settle()` reports `"changed_unverified"` rather than asserting goal completion; `revalidate_element()` rejects drifted (`>12 px`), disabled, missing, or role-changed controls.

---

## 6. Known Limitations

1. **No autonomous loop yet** (intentionally deferred to Phase 5).
2. **`WinOcrWorker` requires Windows PowerShell 5.1** (`powershell.exe`, not `pwsh 7`) and an installed Windows OCR language pack (`en-GB` verified present). Gracefully returns `available=False` if missing.
3. **One-time `WinOcrWorker` startup (`746 ms`) + first OCR (`558 ms`)**: should be warmed asynchronously once ULTRON mode activates (in Phase 5/6) to hide cold latency.
4. **Chrome UIA DOM coverage:** Same Chromium limitation noted in Phase 2A — complex web pages should route through `actions/browser_control.py` (Playwright DOM).
5. **Timed worker abandonment:** When a frozen window stalls `BuildUpdatedCache` past `timeout_s`, `TimedUiaWorker` returns promptly and rejects new jobs until the OS COM call unwinds (no unsafe thread killing).

---

## 7. Remaining Blockers

**None** for Phase 4.

---

## 8. Final Recommendation

- **Phase 3 Verdict:** **PASS**
  - All 4 modules implemented cleanly with zero new dependencies and zero regressions (`194 / 194` core tests passing, exit code `0`).
  - Resident Windows OCR verified live (`80.2 ms` warm p50, `0/8` failures, 100% text accuracy on test frame).
  - Parallel `Snapshotter` and `TimedUiaWorker` operational with clean timeout recovery.
  - Fastpath (`11.8 µs` match) and DSL (`7.3 µs` parse) verified fast and strictly guarded.

**Stopped after Phase 3. Waiting for explicit approval before Phase 4 (Safety, Consent, Redaction, Stop Watcher & Audit Log).**
