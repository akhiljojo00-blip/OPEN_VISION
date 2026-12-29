# VISION / Mark LVII — Master Capability Matrix

Full read-only audit conducted before **Full Capability Gap Closure** (baseline commit `660d16b`). Statuses reflect **actual verified code state**, distinguishing real working code from gaps and external-download dependencies.

Legend: `GREEN` = complete & verified · `PARTIAL` = exists with gaps · `MISSING` = not implemented · `BROKEN` = active bug found · `EXT` = requires external package/model download.

---

## 1. Instant Tier 1 Command Coverage (~0.1s, 0 LLM calls)

| Capability | Pre-Fix Status | Root Cause / Notes |
|---|---|---|
| Window minimize / maximize / restore / focus | `GREEN` | Deterministic Win32 `window_ctrl.py` (`SW_MINIMIZE`/`IsIconic`, `SW_MAXIMIZE`/`IsZoomed`, `SW_RESTORE`). |
| Window switch (`switch window` / `alt+tab`) | `GREEN` | Present in `fastpath.py`. |
| Window snap left / snap right | `MISSING` | Functions exist in `actions/computer_settings.py` (`snap_left`, `snap_right`) but not wired in `fastpath.py`. |
| Show desktop (`minimize all` / `show desktop`) | `MISSING` | `show_desktop()` exists in `actions/computer_settings.py` but not wired in `fastpath.py`. |
| Open site shortcut in existing Chrome | `GREEN` | `open_site` → `window_ctrl.open_url_in_chrome()` (no Edge, no `--new-window`). |
| Open arbitrary URL/domain in existing Chrome | `MISSING` | `open_app` rejects bare domains; `fastpath.py` lacks `open_url` pattern for e.g. `"open github.com"`. |
| Switch existing Chrome tab | `GREEN` | Done inside `open_url_in_chrome()` via UIA `TabItemControl`. |
| New tab / close single matching tab | `GREEN` | Confirmed `close_named_tab` & `close_tab` with verified title check before `Ctrl+W`. |
| Back / forward / reload | `GREEN` | Present in `fastpath.py`. |
| Scroll up / down / left / right | `GREEN` | Present in `fastpath.py`. |
| Scroll top / scroll bottom | `MISSING` | Not wired in `fastpath.py` (`ctrl+home` / `ctrl+end`). |
| Volume up / down / mute / unmute / set% | `GREEN` | Present in `fastpath.py`. |
| Volume toggle mute | `MISSING` | `volume_toggle_mute()` exists in `computer_settings.py`, not wired in `fastpath.py`. |
| Brightness up / down / set% | `MISSING` | `brightness_up/down/set()` exist in `computer_settings.py`, not wired in `fastpath.py`. |
| Media play/pause / next / prev | `GREEN` | Present in `fastpath.py`. |
| Media stop | `MISSING` | `media_stop()` exists in `computer_settings.py`, not wired in `fastpath.py`. |
| Lock screen | `MISSING` | `lock_screen()` exists in `computer_settings.py`, not wired in `fastpath.py`. |
| Screenshot (with privacy guard) | `MISSING` | Not wired in `fastpath.py`; lacks password-field focus guard. |
| Time / date | `MISSING` | Not wired in `fastpath.py` (currently wastes an LLM turn). |
| Battery / CPU / RAM status | `MISSING` | `get_system_status()` exists in `actions/system_monitor.py`, not wired in `fastpath.py`. |
| Pilot Mode toggles (pill, `F6`, checkbox, voice) | `GREEN` | All 4 strictly synced (`gui/window.py`, `gui/ultron_workspace.py`, `ui.py`, `main.py`). |

## 2. Tier 2 UIA + Tier 3 Vision Precision & Speed

| Capability | Pre-Fix Status | Root Cause / Notes |
|---|---|---|
| Exact `Name` + `AutomationId` + `ControlType` match | `GREEN` | `_find_element()` hardened; refuses mismatched `#id` caption verbs. |
| Collision-avoiding Set-of-Marks badges | `GREEN` | `_pick_badge_rect()` prevents top-right caption overlap. |
| Win32 state verification (`IsIconic`/`IsZoomed`/title) | `GREEN` | Verified inside `window_ctrl.py`. |
| Speculative `Snapshotter.kick("partial")` + `take()` | `GREEN` | Wired in `pilot.py` & `loop.py`. |
| Avoid redundant `read_now()` on same-frame re-verify | `PARTIAL` | `loop.py` `DEDUP_MS=200` helps, and `point_mark` audit exists; check `_execute_command` & `window_ctrl` error resilience. |
| Eliminate duplicate Live + Pilot execution | `BROKEN` | **`main.py` `_receive_audio()` still executes `response.tool_call` while `pilot_mode=True`**, causing duplicate/conflicting actions! |

## 3. Voice & Audio Efficiency

| Capability | Pre-Fix Status | Root Cause / Notes |
|---|---|---|
| Suppress Pilot Mode TTS / audio output client-side | `GREEN` | `audio_in_queue` and `out_buf` suppressed in `main.py`. |
| Skip Gemini Live `tool_call` while Pilot Mode active | `BROKEN` | Missing `if self._pilot_mode_active():` guard in `main.py:2241`. |
| Local streaming STT into `PipelineEngine.on_partial` | `PARTIAL / EXT` | `on_partial` exists as a `None` seam only. Neither `vosk`, `sherpa_onnx`, nor `faster_whisper` is installed in Python 3.13 (requires external pip + model download). |

## 4. Skydive-Class UX & Control

| Capability | Pre-Fix Status | Root Cause / Notes |
|---|---|---|
| Act-while-listening stability | `GREEN` | Speculative read-only prep + divergence cancel. |
| Double-`Esc` / mouse-takeover / `Ctrl+Alt+G` stop | `GREEN` | `core/ultron/stop.py` + `screenact.set_halt_fn`. |
| Customizable automation cursor speed | `MISSING` | `MOVE_S = 0.16` hardcoded in `core/screenact.py`. |
| Click-through visual highlight overlay on target rect | `MISSING` | No frameless, click-through `TargetHighlightOverlay` exists in `gui/overlays.py` yet. |

## 5. Free / Local Resilience (OpenUltron-Class)

| Capability | Pre-Fix Status | Root Cause / Notes |
|---|---|---|
| HTTP 429 / 503 rung cooldown & fallback | `GREEN` | `core/gemini.py` + `core/ultron/router.py` cool 429/503/404 rungs. |
| Auto-detect local Ollama fallback when running | `MISSING` | `ollama.exe` is installed on this host, but `ModelRouter` does not probe `127.0.0.1:11434` as a free local fallback when cloud rungs fail with 429/503 or are unset. |
| Honest UI status when provider is down/unset | `PARTIAL` | `router.py` returns structured error text; ensure Pilot Mode surfaces HTTP 429/503 / missing-provider status clearly in HUD log. |

## 6. Hard Safety & Privacy Gates

| Capability | Pre-Fix Status | Root Cause / Notes |
|---|---|---|
| Single-tab-close isolation | `GREEN` | Blocks `close_app`, `close_window`, `Alt+F4`, `Ctrl+Shift+W`, `Ctrl+Q`, `Close (X)`. |
| Non-close negative guards | `GREEN` | `minimize`/`hide`/`shrink`/`maximize`/`restore` never trigger close. |
| `LEVEL_STANDARD` confirmation on close actions | `GREEN` | `safety.classify_action()` gates `Close`, `Close Tab`, `close_tab`, `close_window`. |
| Secret redaction before logs/LLM | `GREEN` | `safety.redact()` + `safety.wrap_untrusted()`. |
| Block screenshots while password field focused | `MISSING` | `screenact.py` blocks typing into `protected` fields, but `Snapshotter.read_now()` & fastpath screenshot capture unconditionally even when a password box has keyboard focus. |

---

## Local Environment Dependency Check (Python 3.13)
- **Installed:** `openwakeword`, `sounddevice`, `pywinauto`, `playwright`, `mss`, `cv2`, `httpx`, `PyQt6`, `numpy`, `pillow`, `google-genai`, `psutil`.
- **Installed binary:** `ollama.exe` (`C:\Users\akhil\AppData\Local\Programs\Ollama\ollama.exe`).
- **Not installed (`EXT`):** `faster_whisper`, `vosk`, `sherpa_onnx`, `piper`.

---

## Post-Fix Status Summary (`scripts/run_benchmark.py` — 5/5 Gates GREEN)

| Batch | Closed Gaps | Final Status |
|---|---|---|
| **Batch A** | Expanded Tier 1 `fastpath.py`: `show_desktop`, `snap_left`, `snap_right`, `open_url` (explicit scheme / `go to` / `visit`, preserving `test_ultron_fastpath` bare-domain rejection), `scroll_top`, `scroll_bottom`, `brightness_up/down/set`, `volume_toggle_mute`, `media_stop`, `lock_screen`, `screenshot` (password-guarded), `time_now`, `date_today`, `system_status` (CPU/RAM/battery). Eliminated duplicate Gemini Live + Pilot `tool_call` execution in `main.py`. | **DONE & VERIFIED** |
| **Batch B** | Added `focused_password_field()` privacy guard in `core/ultron/perception.py` (`Snapshot.privacy_blocked=True`, discards `image`/`thumb` when a password field is focused) and in `fastpath.py` `screenshot`. | **DONE & VERIFIED** |
| **Batch C** | Added `get_cursor_speed()` / `set_cursor_speed()` (`memory/config_manager.py`, `core/screenact.py:effective_move_s()`), click-through `TargetHighlightOverlay` (`gui/overlays.py`, `gui/window.py`, `ui.py`, wired via `screenact.set_highlight_fn()` — fixed `hud_font` import caught by Qt smoke gate), and opt-in `probe_local_ollama()` / `_stream_ollama_local()` fallback in `core/ultron/router.py` (`allow_local_ollama=False` default preserves strict isolation). | **DONE & VERIFIED** (`TargetHighlightOverlay` & cursor speed: **BUILT & NEEDS LIVE CHECK** on physical desktop) |
| **Batch D** | Added `providers/stt_local_stream.py` (`LocalStreamSTT` wrapper for `vosk` / `sherpa_onnx`, graceful honest unavailable message) and wired `PipelineEngine.stream_stt` → `on_partial` seam in `providers/engine_pipeline.py`. | **BLOCKED / REQUIRES EXTERNAL DOWNLOAD** (install `vosk` or `sherpa-onnx` + streaming model weights to enable live local streaming STT) |

**Benchmark (`scripts/run_benchmark.py`):**
- Gate 1 Compile: `162 files compiled cleanly` (`3.96s`)
- Gate 2 Regression Suite: `111/111 passed` (15 modules, `failed=0, errors=0, skipped=0`)
- Gate 3 Intent-Routing Matrix: `121/121 exact (100.0%)`, `critical_misroutes=0`, `median=0.051 ms`
- Gate 4 Headless Qt Smoke: `MainWindow + UltronWorkspace pill/F6/checkbox/signal + TargetHighlightOverlay verified`
- Gate 5 Safety & Defaults: `ultron_enabled=False`, `pilot_mode=False`, `manual_hardware_verified=False` + 19 automation files clean
