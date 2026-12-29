# VISION — Dual-Mode UI Implementation Report (Phases 3–5)

**Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Approach:** Clean-room native **PyQt6** recreation of OpenUltron's strongest visual & interaction patterns — zero React/Tauri runtime added, zero OpenUltron code or third-party assets copied, zero new dependencies installed.

---

## 1. Files Created & Modified

| File | Change | Purpose |
|---|---|---|
| [gui/ultron_workspace.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/gui/ultron_workspace.py) | **Added** | `SystemPulseBar` (`3 px` top activity hairline), `NavRail` (`72 px` persistent rail with `2 px` active bar), `LifecycleStepper` (7 ordered real stages), and `UltronWorkspace` (Mode 2 control view) |
| [actions/vision_task.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/actions/vision_task.py) | **Updated** | Added zero-LLM `routing_preview(text)` and `last_route_info()` exposing real `ModelRouter.last_metrics` (never secrets or invented values) |
| [gui/window.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/gui/window.py) | **Updated** | Wired `SystemPulseBar`, `NavRail`, `QStackedWidget` (`0=JARVIS`, `1=ULTRON`), `_workspace_mode_sig`, `_set_workspace_mode()`, `_toggle_workspace_mode()`, `_dispatch_ultron_task()`, live `SystemPulseBar`/`UltronWorkspace` updates in `_apply_state()` and `_update_ultron_status()`, non-overlapping floating `_ultron_pill` (auto-hidden inside ULTRON view), and guarded `wake-state-warm` emit on close |
| [gui/vision_panel.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/gui/vision_panel.py) | **Updated** | Immediate `hide()` + `setParent(None)` before `deleteLater()` when refreshing audit rows to prevent transient paint overlap |
| [ui.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/ui.py) | **Updated** | Sets `self._win._ui_ref = self` and exposes thread-safe `set_workspace_mode(mode: str)` |

---

## 2. Implemented Features vs Deferred Features

### Implemented & Connected to Real VISION Backend
- **Persistent non-destructive navigation (`NavRail` + `QStackedWidget`):** Switches instantaneously between **JARVIS** (`0`) and **ULTRON** (`1`) without restarting, interrupting voice, or cancelling active tasks. Quick links open **Console** (`VisionConsoleOverlay`), **Models** (`ProvidersOverlay`), and **Setup** drawer.
- **3 px `SystemPulseBar`:** Paints `idle` (muted cyan), `listening` (green), `speaking` (cyan pulse), `thinking` (cyan sweep), `ultron_active` (amber sweep), and `error` (red). **Zero timer CPU when idle.**
- **Mode 1 — JARVIS:** Entire existing HUD (`HudCanvas`, `Reactor3D`/`HoloAvatar`, gauges, tasks/routines, transcript, command input, mic/interrupt, camera/video/quiz/content stack) preserved intact.
- **Mode 2 — ULTRON (`UltronWorkspace`):**
  - Displays real state badge: `Disabled` / `Ready (restricted)` / `Executing`.
  - Safe two-step inline confirmation before enabling restricted mode (default `ultron_enabled=False`, `manual_hardware_verified=False`).
  - Goal input + `Run` + `Redirect active task` checkbox dispatching off the Qt thread via existing `actions.vision_task.run_desktop_task()`.
  - Prominent **`Stop task`** button wired directly to `self._on_ultron_stop_clicked` → `actions.vision_task.cancel_active_task()`.
  - Real 7-stage **`LifecycleStepper`** (`Observe → Analyze → Plan → Stream → Execute → Verify → Done`) driven strictly by `ExecutionEngine` `on_progress` callbacks.
  - Zero-LLM **`routing_preview()`** showing route, model, complexity, local vs cloud, credential pool, and reason dynamically as you type, plus **`last_route_info()`** showing real `RouteMetrics` from the last call.
  - Independent `JARVIS` vs `ULTRON` budget/usage readout, 6 boolean-only provider badges (`JARVIS`, `ULTRON`, `xAI`, `OpenRouter`, `NVIDIA`, `HF`), and live redacted `AuditLog` feed.
- **Theme compatibility:** Uses exclusively `gui.theme.C` hex values and `gui.style.{px_font,hud_font,btn_css,scroll_css}`, so live accent re-theming continues to work.

### Explicitly Deferred (Not Part of This UI Task)
- Continuous live desktop video perception (remains snapshot + speculative `kick()`).
- Transparent user-facing pointing/coaching overlay (Nūs Companion style).
- Semantic Playwright DOM verbs inside `ExecutionEngine`'s 9-verb DSL.
- Live external cloud model benchmark runs & physical hardware STOP validation (`manual_hardware_verified=False`).

---

## 3. Licensing & Attribution Compliance

- **OpenUltron (Apache 2.0, Copyright 2026 Nitish / OpenJarvis):** Credited in `gui/ultron_workspace.py` docstring and `VISION_OPENULTRON_UI_AUDIT.md`. **No** source files, stylesheets, SVGs, binaries, or third-party assets (Lee Perry-Smith CC BY 3.0 head scan, WeSpeaker CC BY 4.0) were copied.
- **Mark LVII (`LICENSE`, CC BY-NC 4.0):** Preserved completely untouched.
- **New dependencies added:** **None.**
