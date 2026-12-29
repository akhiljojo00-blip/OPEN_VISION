# VISION — Phase 6A Full-System Architecture, Security & Engineering Audit

**Audit Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Mode:** READ-ONLY AUDIT (zero source, config, dependency, or database modifications)  
**Runtime Inspected:** Windows 11 Home (`10.0.26300`), Python `3.13.17` (`py -3.13`)  
**Readiness Decision:** **`PASS WITH CONDITIONS`** *(see Section 15 for per-track authorization matrix).*

---

## 1. Executive Summary

An independent, read-only engineering and security audit was conducted across the original JARVIS Mark LVII foundation and Phases 2–5 VISION/ULTRON additions.

- **Core foundation intact:** Original JARVIS voice, Gemini Live (`main.py:119, 2650-2777`), `core/confirm.py` binding (`main.py:2707-2709`), provider lazy loading (`providers/registry.py`), DPAPI fail-closed credential encryption (`memory/config_manager.py:34-120`), and frozen AirControl remain preserved and cleanly separated. Zero circular imports were detected across 16 core/ultron/provider modules.
- **No `CRITICAL` defects verified.** However, **5 `HIGH`**, **7 `MEDIUM`**, **3 `LOW`**, and **3 `INFORMATIONAL`** findings were identified directly from source inspection.
- **Key pre-integration blockers:** `ExecutionEngine.run()` never calls `StopController.start_watching()` (`F6A-01`), `redirect()` / `reset()` carries a cross-thread stop-event race (`F6A-02`), legacy `actions/computer_control.py` bypasses Phase 4 safety/consent/audit (`F6A-03`), `ModelRouter._stream_provider()` cancels consumption rather than closing active HTTP SSE streams (`F6A-04`), and 2 of the 5 target providers (NVIDIA NIM, Hugging Face Inference) are absent from `providers/llm_openai.py` (`F6A-05`).
- **Known Phase 5 trailing-DSL verification defect confirmed:** `core/ultron/loop.py:830-875` (`for ev in splitter.finish():`) omits `_verify_after()`, `audit.record()`, `max_extra_actions`, `round_cmds.append()`, and `_cancelled()` checks (`F6A-06`).
- **Integrity preserved:** `memory/ultron_audit.db` SHA-256 remained byte-identical before and after read-only verification (`2C93C2320AC240F6D72A56248DEE485E69A168B931422E0B00D4FC811A3814C8`). `manual_hardware_verified` remains `False` (restricted mode active).

---

## 2. Actual Workspace Baseline

- **Git status:** Not a Git repository (`GIT_EXISTS=False`).
- **Python runtime:** `py -3.13` → `Python 3.13.17`.
- **Key installed versions (`importlib.metadata`):** `PyQt6 6.11.0`, `google-genai 2.29.0`, `httpx 0.28.1`, `requests 2.34.2`, `certifi 2026.7.22`, `playwright 1.63.0`, `pyautogui 0.9.54`, `pyperclip 1.11.0`, `pillow 12.3.0`, `opencv-python 4.14.0.94`, `mss 10.2.0`, `psutil 7.2.2`, `cryptography 49.0.0`, `fastapi 0.143.0`, `uvicorn 0.54.0`, `pywinauto 0.6.9`, `comtypes 1.4.17`, `numpy 2.5.3`, `pynvml 13.0.1`.
- **Persistent state present:** `config/api_keys.json` (not read for values), `config/api_keys.json.bak`, `memory/long_term.json`, `memory/routines.json`, `memory/ultron_audit.db`.
- **Untracked backup files present:** `gui/window.py.bak`, `ui.py.bak`.
- **Previous reports present:** `PHASE2A_CLOSURE_REPORT.md`, `PHASE2B_SAFETY_CLOSURE_REPORT.md`, `PHASE3_IMPLEMENTATION_REPORT.md`, `PHASE4_SAFETY_CLOSURE_REPORT.md`, `PHASE5_EXECUTION_ENGINE_REPORT.md`.

---

## 3. Component Inventory

| Component | Main Files | Purpose | Dependencies | Callers / Entry Points | Test Coverage | Integration Status | Known Limitations |
|---|---|---|---|---|---|---|---|
| JARVIS Core & Live | `main.py`, `ui.py`, `gui/*` | Voice loop, Gemini Live session, Qt HUD | `PyQt6`, `google-genai`, `sounddevice`, `numpy` | User launch | Indirect (`test_security`, `providers._tests`) | Live (unchanged) | `ExecutionEngine` not yet wired into `main.py` |
| Input Arbitrator | `core/input_arbitrator.py` | Lease (`idle`/`aircontrol`/`ultron`), preemption, stop broadcast | stdlib | `gesture_controller`, `fastpath`, `stop`, `loop` | `test_phase2_foundation` | Integrated | Single global lease |
| Perception & Actuation | `core/screenview.py`, `core/screenact.py` | Bulk-cached UIA, Unicode typing, self-window & protected-field guards | `pywinauto`, `comtypes`, `pyautogui`, `pyperclip`, `psutil` | `computer_control`, `fastpath`, `perception`, `loop` | `test_phase2_foundation`, `test_ultron_stop` | Integrated | `focus_app` & mid-`hover` lack halt check (`F6A-12`) |
| Legacy Desktop Tool | `actions/computer_control.py`, `actions/screen_processor.py` | Legacy mouse/keyboard/window control & RGB→JPEG capture | `core.screenact`, `mss`, `pillow` | `core/action_loader.py` (JARVIS tool) | `test_phase2_foundation` | Integrated (JARVIS) | Bypasses `safety`/`confirm`/`audit` (`F6A-03`) |
| DSL & Fastpath | `core/ultron/dsl.py`, `core/ultron/fastpath.py` | 9-verb DSL parser, `StreamSplitter`, zero-LLM commands | `core.appidentity`, `core.screenact`, `core.input_arbitrator` | `loop.py` | `test_ultron_dsl` (7), `test_ultron_fastpath` (6) | Standalone + `loop` | Standalone `fastpath` omits audit (`F6A-14`) |
| Perception & OCR | `core/ultron/perception.py`, `_win_ocr_worker.ps1`, `verify.py` | `TimedUiaWorker`, resident PS 5.1 OCR, `Snapshotter`, 64×40 settle diff | `numpy`, `pillow`, `powershell.exe` | `loop.py` | `test_ultron_perception` (5), `test_ultron_verify` (7) | Standalone + `loop` | Dialog/window-change helpers unused in `loop` (`F6A-11`) |
| Safety / Audit / Stop | `core/ultron/safety.py`, `audit.py`, `stop.py` | Risk classification, redaction, SQLite WAL audit (5k cap), stop watcher | `sqlite3`, `ctypes`, `core.outcome`, `core.screenact` | `confirm.py`, `browser_control.py`, `loop.py` | 19 unit tests | Partial (`start_watching` uncalled in `loop`, `F6A-01`) | Physical hardware checks pending (`F6A-18`) |
| Confirmation Gate | `core/confirm.py` | Two-tier HUD confirmation (`standard`/`firm`), hash/revalidate binding | `threading`, `core.ultron.audit` | `main.py`, `computer_settings`, `browser_control`, `loop` | `test_ultron_confirm_browser` | Integrated | Single global `_pending` slot (`F6A-10`) |
| Browser Control | `actions/browser_control.py` | Native open + Playwright DOM + password/URL/SPA revalidation | `playwright`, `core.confirm`, `core.ultron.safety/audit` | `core/action_loader.py`, `loop.py` | `test_ultron_confirm_browser`, `test_ultron_loop` | Integrated | Raw `get_text` returned to non-loop callers |
| Streaming Router | `core/ultron/router.py` | Streaming over `core/gemini.py` ladders & `providers/` | `core.gemini`, `providers.registry`, `httpx` | `loop.py` | `test_ultron_router` (4) | Standalone + `loop` | No socket abort on cancel (`F6A-04`); no usage tokens |
| Vision Fallback | `core/ultron/vision_fallback.py` | Optional Set-of-Marks bbox/badge validator | `pillow`, `numpy`, `safety`, `verify` | Intended for `loop.py` | `test_ultron_vision_fallback` (3) | **Unwired** (`mark_map=None`, `F6A-08`) | Not invoked automatically in `loop.py` |
| Execution Loop | `core/ultron/loop.py` | Unified streaming autonomous state machine | All `core.ultron.*`, `confirm`, `screenact`, `input_arbitrator` | Ready for wiring (not in `main.py`) | `test_ultron_loop` (7) | Not yet wired into `main.py` | `F6A-01`, `F6A-02`, `F6A-06`, `F6A-07`, `F6A-08`, `F6A-09` |
| Providers | `providers/registry.py`, `base.py`, `llm_openai.py`, `engine_pipeline.py` | Lazy OpenAI-compat, Whisper, Piper/SAPI/ElevenLabs | `httpx` | `core/gemini.py`, `gui/providers_panel.py`, `router.py` | `providers._tests` (99) | Integrated (3 of 5 targets) | NVIDIA NIM & HF missing (`F6A-05`) |
| AirControl (Frozen) | `core/gesture_*.py`, `core/hand_tracker.py` | Optional hand-gesture pointer (disabled by default) | `mediapipe`, `opencv-python` | Standalone optional | `tests/test_aircontrol.py` | Frozen / isolated | Zero references in `main.py` or `core/ultron/` |

---

## 4. Architecture Assessment

The clean separation between `main.py`/`gui/` (Qt main thread + asyncio Live thread) and `core/ultron/` (zero Qt imports, zero AirControl imports, worker-thread safe) matches the intended architecture. All 16 core/ultron/provider modules load without circular imports. However, `core/ultron/` is currently a well-tested library layer that is only partially wired into `main.py` (only `core/confirm.py` and `actions/browser_control.py` currently import `core.ultron.audit`/`safety` at runtime).

---

## 5. Original JARVIS Preservation Assessment

- `main.py:119, 2650-2777`: Original Gemini Live session flow and `LIVE_MODEL` selection remain unchanged.
- `main.py:2707-2709`: `confirm_gate.bind(...)` continues using the original 2-arg `show(title, detail)` / `hide()` contract; `gui/window.py` was not modified.
- `core/gemini.py`: Unchanged; default installs never import `providers/` unless configured.
- `actions/browser_control.py`: Preserves all 14 `TOOL` parameter keys and native navigation (`go_to`, `search`, `new_tab`).
- AirControl: Frozen, unmodified, disabled by default, zero imports in `main.py` or `core/ultron/`.
- **Note:** `actions/computer_control.py` preserves legacy JARVIS tool compatibility, **but** does not route dangerous hotkeys or outbound submits through Phase 4 `safety.py`/`confirm.py`/`audit.py` (`F6A-03`).

---

## 6. Phase 2–5 Implementation Assessment

- **Phase 2 (`input_arbitrator`, `screenview`, `screenact`, `screen_processor`):** Strong foundation. Bulk-cached UIA, `_PROP_VALUE_VALUE` excluded from bulk cache, self-window and OS `protected` guards work. Minor gap: `screenact.focus_app()` and mid-`hover()` lack `is_halted()` checks (`F6A-12`).
- **Phase 3 (`dsl`, `fastpath`, `perception`, `verify`):** Clean, strict parser with leak muting and partial-line buffering. `TimedUiaWorker` isolates COM thread; resident PS 5.1 OCR uses timed reader + terminate fallback. Minor gap: standalone `fastpath.execute()` skips audit (`F6A-14`).
- **Phase 4 (`safety`, `audit`, `stop`, `confirm`, `browser_control`):** Solid classification, redaction, WAL retention, fail-closed consent tiers, and SPA element fingerprinting. Gaps: `confirm._pending` is a single global slot (`F6A-10`); `stop.start_watching()` is never called by `loop.py` (`F6A-01`).
- **Phase 5 (`router`, `vision_fallback`, `loop`):** Clean lifecycle and untrusted wrapping, **but** four concrete integration defects remain in `loop.py` (`F6A-01`, `F6A-02`, `F6A-06`, `F6A-07`), `vision_fallback` is unwired (`F6A-08`), `_cmd_key` allows cross-verb `_blocked_keys` bypass (`F6A-09`), and `router._stream_provider()` does not abort live SSE sockets on cancellation (`F6A-04`).

### Mandatory Known Defect Verification (`splitter.finish()` in `core/ultron/loop.py:830-875`)

**CONFIRMED.** The trailing-line flush block `for ev in splitter.finish():` duplicates execution logic without:
1. Calling `_verify_after()` (leaves trailing `open`/`click`/`point`/`type`/`press`/`scroll` unverified).
2. Calling `self._audit.record(...)` (missing audit row for trailing command).
3. Granting `max_extra_actions` when `progress_made=True` (premature `STATUS_TIMEOUT`).
4. Appending to `round_cmds` (can misreport `planner error` on empty router error edge cases).
5. Checking `self._cancelled(epoch)` inside the `for` loop between multiple flushed events.
6. Updating `metrics.actions_verified`.

**Required regression test:** Stream a single command with **no trailing newline** (e.g., `'open "notepad"'` followed by EOF) and assert `_verify_after()` ran, audit row exists, `actions_verified` updated, and cancellation stops flush execution.

---

## 7. Security and Safety Assessment (`/insecure-defaults`)

- **DPAPI credential storage (`memory/config_manager.py:34-120`):** Fail-closed (raises `RuntimeError` on `CryptProtectData` failure, refuses plaintext fallback). Same-user malware limitation properly documented.
- **No fail-open TLS or wildcard CORS found:** `core/cloud.py:288-296, 329-335` uses certificate-fingerprint pinning (`F6A-16`, benign by design). `dashboard/server.py` enforces HTTPS port 8001 with AES-256-GCM + PBKDF2 (200k rounds) and HTTP→HTTPS redirect on port 8000.
- **No `shell=True`, `pickle.loads`, or `yaml.load` active in runtime paths.**
- **Prompt injection & untrusted data:** `_build_untrusted_context()` wraps window, UIA, OCR, browser, and mark data in `safety.wrap_untrusted()` and masks `el.protected` as `[PROTECTED]`. **Gap (`F6A-13`):** visible OCR/browser/non-protected UIA text is not scrubbed with `safety.redact()` before cloud transmission.
- **Non-bypass gap (`F6A-09`):** `_cmd_key()` prefixes verb (`click:...` vs `point:...`), so non-password blocked targets should also key on normalized target label/hash.
- **Legacy bypass (`F6A-03`):** `actions/computer_control.py` bypasses `safety.py`/`confirm.py`/`audit.py`.

---

## 8. Provider / Model Architecture Assessment (5 Target Providers)

| Target Provider | Current Status in `providers/llm_openai.py` | Streaming | Socket Cancel | Usage/Tokens | Multimodal | Auth |
|---|---|---|---|---|---|---|
| Google AI Studio / Gemini API | **Present** (`gemini`, `PRESETS["Google Gemini"]` + native `core/gemini.py`) | Yes | Queue-stop only (`F6A-04`) | No | Yes | DPAPI `gemini_api_key` |
| xAI / Grok API | **Present** (`xai`, `https://api.x.ai/v1`) | Yes (SSE) | Queue-stop only (`F6A-04`) | No | Model-dependent | DPAPI provider `api_key` |
| OpenRouter | **Present** (`openrouter`, `https://openrouter.ai/api/v1`) | Yes (SSE) | Queue-stop only (`F6A-04`) | No | Model-dependent | DPAPI provider `api_key` |
| NVIDIA API / NIM | **MISSING** | Not configured | — | — | — | Not configured |
| Hugging Face Inference | **MISSING** | Not configured | — | — | — | Not configured |

**Architectural recommendation for Phase 6B (no implementation performed):**
- Extend the existing `providers/llm_openai.py` `CATALOG` with **NVIDIA API / NIM** and **Hugging Face Inference** OpenAI-compatible router entries instead of building a second router.
- Add optional `stream_options: {"include_usage": True}` parsing into `RouteMetrics` (never assuming every endpoint returns usage).
- Add a cached, benchmark-driven **model-selection registry** storing **1 primary FAST**, **1 primary SMART**, **1 tested fallback**, and optional vision specialist — never probing all 5 providers per user turn.
- Keep all provider credentials optional under `config/api_keys.json` via `memory/config_manager.py` (DPAPI encrypted, independent enable/disable).
- Add explicit `asyncio.Task` cancellation / `httpx` client closure inside `ModelRouter._stream_provider()` (`F6A-04`).

---

## 9. Cross-System Integration Findings

- **GUI ↔ Worker threads:** No Qt imports exist in `core/ultron/`. `confirm.py` marshals safely via `gui/window.py` signals.
- **`ExecutionEngine` ↔ `StopController`:** Missing `start_watching()` (`F6A-01`) and cross-thread `redirect()`/`reset()` race (`F6A-02`).
- **`ExecutionEngine` ↔ `confirm.py`:** `type ... submit` omits `confirm.request()` (`F6A-07`); global `_pending` can overwrite concurrent prompts (`F6A-10`).
- **`ExecutionEngine` ↔ `vision_fallback.py`:** `mark_map=None` leaves visual fallback unwired (`F6A-08`).
- **`ExecutionEngine` ↔ `verify.py`:** `detect_new_dialogs()` and `detect_window_change()` are uncalled (`F6A-11`).
- **`ModelRouter` ↔ `httpx` / `genai`:** Stream cancel exits consumer loop without aborting underlying socket/thread (`F6A-04`).

---

## 10. Performance and Resource Findings

Historical verified measurements from Phases 2–5 (Windows 11 Build 26300, i5-13420H, 16 GB RAM, RTX 2050 4 GB VRAM):
- Screen capture direct RGB→JPEG: `87.6 ms` median (2.22× faster than prior PNG round-trip).
- UIA cached scan (Chrome post-F-04): `292.9 ms` p50 (vs BFS `2,535.6 ms`); Notepad `94.2 ms`; Explorer `260.9 ms`.
- Resident PS 5.1 `WinOcrWorker`: `80.2 ms` warm p50, `112.7 ms` p95.
- `FASTPATH_MATCH`: `10.2 µs` p50; `SAFETY_CLASSIFY`: `57 µs` p50; `AUDIT_RECORD`: `0.65 ms` p50.
- Win32 emergency-stop UP release: `9.8–12.0 ms` p50, `27.8–28.8 ms` p95 (`<100 ms` software target).
- **Avoidable risk:** Cancelled provider SSE threads stay alive holding sockets/memory until server timeout (`F6A-04`).
- **Not yet measured:** Live cloud TTFT and end-to-end completion time across the 5 target providers (`F6A-18`). No multi-model local VRAM loading is recommended on the 4 GB RTX 2050.

---

## 11. Licensing and Supply-Chain Findings (`/supply-chain-risk-auditor`)

- **Project license:** `CC BY-NC 4.0` (non-commercial only). `LICENSE` header still reads `MARK 56 — JARVIS` (`F6A-15`).
- **Clean-room status:** OpenUltron and Nūs Companion concepts (`Apache-2.0`) were adapted in clean-room Python without copying source files or bundling GPLv3+ `espeak-ng-data`.
- **`.gitignore`:** Properly excludes `config/api_keys.json`, `config/certs/`, `config/whatsapp_web/`, OAuth tokens, `memory/long_term.json`, and `memory/*.db`. Untracked `.bak` files (`ui.py.bak`, `gui/window.py.bak`) remain in workspace (`F6A-15`).
- **Supply-chain collector status (`F6A-17`):** `gh auth status` returned unauthenticated, `uv` is not installed, and Phase 6A forbids network/state changes; therefore `supply-chain-risk-auditor/scripts/collect.py` was **NOT RUN**. Note that `requirements.txt` contains unpinned packages (`yt-dlp`, `pyautogui`, `pyperclip`, `pywinauto`, etc.) and no lockfile (`uv.lock` / hashed lock) is present.

---

## 12. Test Evidence and Limitations

See [PHASE6A_TEST_EVIDENCE.md](file:///c:/Users/akhil/Downloads/Mark-LVII-main/PHASE6A_TEST_EVIDENCE.md) for exact commands, exit codes, DB integrity hash, skipped tests, and outstanding physical-hardware checks.

---

## 13. Complete Issue Register

See [PHASE6A_FINDINGS_REGISTER.md](file:///c:/Users/akhil/Downloads/Mark-LVII-main/PHASE6A_FINDINGS_REGISTER.md) for all 18 numbered findings with line ranges, reproduction conditions, impact, fixes, regression tests, and blocking status.

---

## 14. Recommended Remediation Order

1. **Before connecting `ExecutionEngine` to `main.py`:** Fix `F6A-01` (`start_watching` lifecycle), `F6A-02` (`redirect`/`reset` race), `F6A-04` (real HTTP stream cancellation), `F6A-06` (consolidate `splitter.finish()` execution helper), `F6A-07` (`type ... submit` confirmation call), `F6A-09` (target-based `_blocked_keys`), and `F6A-12` (`focus_app`/mid-`hover` halt checks).
2. **During Phase 6B (5-provider architecture):** Address `F6A-05` (add NVIDIA NIM + Hugging Face Inference, usage parsing, benchmark-driven FAST/SMART selection).
3. **Before dual-mode / broad autonomy:** Address `F6A-03` (legacy `computer_control` safety/confirm/audit), `F6A-08` (wire `vision_fallback`), `F6A-10` (keyed/queued `confirm._pending`), `F6A-11` (`detect_new_dialogs`/`detect_window_change`), `F6A-13` (redact untrusted context before cloud calls), `F6A-14` (fastpath audit), and `F6A-15` (cleanup `.bak` / license header).
4. **Before `manual_hardware_verified=True`:** Execute all physical checks in `F6A-18` and record live cloud provider benchmarks.

---

## 15. Phase 6B Readiness Decision

**Overall Verdict: `PASS WITH CONDITIONS`**

| Authorization Scope | Decision | Condition |
|---|---|---|
| Begin 5-provider / model-selection architecture (Phase 6B) | **PERMITTED** | Reuse `providers/llm_openai.py` + `ModelRouter`; include `F6A-04` socket-cancel design & `F6A-05`. |
| Begin execution-engine defect corrections | **PERMITTED** | Fix `F6A-01`, `F6A-02`, `F6A-06`, `F6A-07`, `F6A-08`, `F6A-09`, `F6A-11`, `F6A-12`, `F6A-13`. |
| Connect `ExecutionEngine` to `main.py` / HUD | **BLOCKED (conditional)** | Fix `F6A-01`, `F6A-02`, `F6A-03`, `F6A-06`, `F6A-07`, `F6A-10` first. |
| Enable unrestricted autonomous execution | **BLOCKED** | Requires all `HIGH` fixes **plus** human sign-off on all physical checks in `F6A-18`. |

**Read-only audit complete. Stopped before Phase 6B pending explicit approval.**
