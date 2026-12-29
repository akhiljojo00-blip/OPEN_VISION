# VISION / Mark LVII — Final Architecture & Acceptance Benchmark

This document is the permanent finish-line specification for `Mark-LVII-main`. Automated pass/fail verification lives in [`scripts/run_benchmark.py`](../scripts/run_benchmark.py) and exits `0` **only** when every gate passes.

## Target Architecture

All execution flows through one safety-governed stack (no parallel execution engine, no Qt imports outside `gui/` and `ui.py`):

```
Voice / Text / Dashboard
  ├─ Deterministic intercepts (main.py): voice stop, Pilot Mode toggle
  ├─ Pilot Mode silent coordinator (core/ultron/pilot.py)
  │    ├─ Speculative read-only prep on partials: Snapshotter.kick("partial") + fastpath.match()
  │    └─ Tier 1 → Tier 2/3 dispatch (zero TTS / zero request_say)
  ├─ Tier 1 — Deterministic Fastpath (core/ultron/fastpath.py + window_ctrl.py)
  ├─ Tier 2 — UIA / DOM Targeting + Verification (core/ultron/loop.py + screenview.py + screenact.py + browser_adapter.py)
  └─ Tier 3 — Set-of-Marks Visual Fallback (core/ultron/vision_fallback.py + ModelRouter TIER_FAST)
```

Shared safety, confirmation, audit, and stop primitives remain mandatory across every tier: `core/ultron/safety.py`, `core/confirm.py`, `core/ultron/audit.py`, `core/input_arbitrator.py`, and `core/ultron/stop.py`.

## Exit Criteria (5 Automated Gates)

| Gate | Requirement |
|---|---|
| **1. Compile Gate** | `python -m py_compile` succeeds cleanly on `main.py`, `ui.py`, `memory/config_manager.py`, `core/`, `actions/`, `gui/`, and `tests/`. |
| **2. Regression Suite Gate** | `tests/test_pilot_mode.py`, `tests/test_window_precision.py`, `tests/test_browser_precision.py`, and all `tests/test_ultron_*.py` modules pass 100% with zero skipped/weakened tests. |
| **3. Intent-Routing Accuracy Matrix** | ≥ 40 realistic voice phrases (fillers, shortcuts, STT mishears, compound/unsafe inputs): **≥ 95% exact target**, **0% critical misroutes** (minimize/hide/single-tab-close never route to `close_app` / `close_window` / `Alt+F4`), and **median local match latency < 50 ms** (0 LLM calls). |
| **4. Headless Qt Smoke Gate** | Under `QT_QPA_PLATFORM=offscreen`, `MainWindow` + `UltronWorkspace` load cleanly with temp config; `PILOT · OFF/ON` header pill, `F6` shortcut, footer hint `F6 PILOT`, `_pilot_chk`, and `_pilot_mode_sig` remain strictly synced. |
| **5. Safety & Defaults Gate** | Code defaults against empty temp config are `ultron_enabled=False`, `pilot_mode=False`, and `manual_hardware_verified=False`. Static scan confirms zero `shell=True`, zero `TerminateProcess`, zero `--new-window`, and zero `manual_hardware_verified=True` in `core/ultron/`, `actions/browser_control.py`, and `actions/computer_control.py`. |

## Hard Safety & Isolation Invariants

- **Single-tab close isolation:** Goals mentioning `"tab"` with a close verb hard-block `computer_control:close_app`, `window_ctrl.close_window`, `Alt+F4`, `Ctrl+Shift+W`, `Ctrl+Q`, `Ctrl+Shift+Q`, and window caption `Close (X)` buttons. Only `Close Tab` controls or verified `Ctrl+W` (after matching UIA `TabItemControl`, focusing, and verifying the active title) are allowed.
- **Non-close window isolation:** Phrases containing `minimize`, `hide`, `shrink`, `maximize`, or `restore` can never trigger close actions or shortcuts.
- **No blind guessing:** Missing or ambiguous targets return honest no-ops (`no visible window matched`, `ambiguous window target`, `no tab matching ... found`).
- **Existing Chrome reuse:** Opening web shortcuts/URLs while `chrome.exe` is running switches to an existing matching tab first, or invokes `chrome.exe <url>` directly (no Edge fallback via `os.startfile`/`webbrowser.open`, no `--new-window`, no blank Playwright window).
- **Confirmation gates:** Window/tab close actions require `LEVEL_STANDARD` confirmation (never `LEVEL_ALLOW`).
- **Test & benchmark isolation:** Benchmark runs use temp config and temp `AuditLog`; `config/api_keys.json` and `memory/ultron_audit.db` must remain untouched.

## Known Future Extensions (Out of Scope for Current Benchmark)

- Local streaming STT backend (e.g., `sherpa-onnx` or revived `VoskSTT`) plugged into `PipelineEngine.on_partial` so Pilot Mode incurs zero Gemini Live server-side audio generation.
