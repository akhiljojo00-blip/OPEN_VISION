# VISION — Unified Dual-Mode UI Design Plan (Phase 2)

**Date:** 2026-12-24  
**Scope:** Native PyQt6 design integrating OpenUltron's strongest visual & interaction principles into VISION's existing `gui/` architecture while keeping a single shared intelligence, router, execution, safety, and audit stack.

---

## 1. Compact Design Token System (Revised Against `frontend-design` Criteria)

### Color Palette (built on existing `gui/theme.py:C` so live re-theme stays intact)
- **Canvas & Surfaces:** `C.BG` (`#00060a`), `C.PANEL` (`#010d14`), `C.PANEL2` (`#010f18`), `C.BAR_BG` (`#011520`) — quiet, low-glare surfaces with disciplined `1px` `C.BORDER` hairlines (avoiding neon box spam).
- **JARVIS Mode Accent:** `C.PRI` (`#00d4ff`) / `C.PRI_DIM` (`#007a99`) — calm conversational presence.
- **ULTRON Mode Accent:** `C.ACC` (`#ff6b00`) / `C.RED` (`#ff3355`) for active execution & STOP affordance — unmistakably distinct from JARVIS without turning the whole window red.
- **Semantic Status:** `C.GREEN` (`#00ff88` ready/verified), `C.ACC2` (`#ffcc00` confirmation/caution), `C.RED` (`#ff3355` blocked/error/stop), `C.WHITE` (`#d8f8ff` primary text), `C.TEXT_MED` (`#5ab8cc` body), `C.TEXT_DIM` (`#3a8a9a` secondary).

### Typography
- **Display & UI:** `Bahnschrift` / `Segoe UI` via `px_font()` / `hud_font()` (existing zero-download system stack).
- **Telemetry & figures:** `Cascadia Mono` / `Consolas` (`mono=True`) for timestamps, latencies, budgets, and token counts so live numbers never jitter.
- **Copy style:** Plain sentence-case verbs (`"Stop task"`, `"Enable restricted mode"`, `"Open console"`), concise user-facing names, zero invented stats.

### Principles
1. **One bold focal element:** The top `3px` **SystemPulse** hairline + compact **mode indicator** orient the user instantly; every surrounding panel stays restrained.
2. **Real sequence numbering only where ordered:** The **ULTRON lifecycle stepper** (`Observe → Understand → Plan → Stream → Execute → Verify → Complete`) genuinely is a sequential pipeline — everything else stays unnumbered.
3. **Truthful live telemetry:** Every status pill, lifecycle step, model route, budget line, and audit row comes straight from real `core/ultron/*` and `actions/vision_task.py` APIs.
4. **Safe non-destructive switching:** Switching between **JARVIS** and **ULTRON** pages in `QStackedWidget` **never** restarts the app, **never** interrupts voice, and **never** cancels or corrupts an active task (the active pill & STOP button remain accessible from both views!).

---

## 2. Layout Architecture (ASCII Wireframes)

### Persistent Chrome (shared across both modes)
```text
┌────────────────────────────────────────────────────────────────────────────┐
│ [══ SystemPulse 3px live bar (cyan idle / pulse thinking / amber task) ══] │
│ (●) VISION         [⚙] [≡]     [● LISTENING]   [JARVIS | ULTRON]   23:12   │
├──────┬─────────────────────────────────────────────────────────────────────┤
│      │                                                                     │
│ NAV  │                    QStackedWidget Workspace                         │
│ RAIL │              (index 0 = JARVIS  |  index 1 = ULTRON)                │
│ 72px │                                                                     │
│      │                                                                     │
│ ▐Jar │   * Active ULTRON status pill + STOP button float cleanly above     │
│  Ult │     both views whenever a task is active or just finished.          │
│  Con │                                                                     │
│  Prv │                                                                     │
│  Set │                                                                     │
│      │                                                                     │
├──────┴─────────────────────────────────────────────────────────────────────┤
│ [ Engine · Gemini Live | Mic · Live | Route · local fastpath | Protocol ] │
└────────────────────────────────────────────────────────────────────────────┘
```

### Workspace 0 — JARVIS Mode (existing conversational HUD preserved intact)
```text
┌──────────────────┬─────────────────────────────┬───────────────────────────┐
│ Systems gauges   │   Avatar / Reactor / Video  │   Conversation transcript │
│ Network spark    │   or Camera stack           │                           │
│ Status / Engine  ├─────────────────────────────┤                           │
│ Tasks / Routines │   Content / Code / Quiz     │   Command input + Mic     │
└──────────────────┴─────────────────────────────┴───────────────────────────┘
```

### Workspace 1 — ULTRON Mode (OpenUltron-inspired desktop-control workspace)
```text
┌────────────────────────────────────────────────────────────────────────────┐
│ ULTRON · Restricted Mode          [Disabled / Ready / Running]  [■ STOP]   │
│ Physical validation pending · unrestricted autonomy off · AirControl off   │
├──────────────────────────────────────┬─────────────────────────────────────┤
│  Goal / Task Input                   │  Active Route & Model Selection     │
│  [Type a desktop task...   ] [Run]   │  Route:   Local deterministic /     │
│  [ ] Redirect active task            │           Cloud planner             │
│                                      │  Model:   actual last / selected    │
│  Execution Lifecycle                 │  Reason:  actual routing_reason     │
│  ● Observe → Understand → Plan →     │  Budget:  JARVIS N/1000 · ULTRON    │
│    Stream → Execute → Verify → Done  │           N/200 (~$X.XX est.)       │
│  Perception: snapshot · UIA + OCR    │  Keys:    JARVIS ready · ULTRON ?   │
│  Active detail / last outcome        │  [Manage providers] [Console]       │
├──────────────────────────────────────┴─────────────────────────────────────┤
│  Recent Redacted Audit Activity (live from core.ultron.audit)    [Refresh] │
│  23:10:04  fastpath:open_app        [allow]    success     4.2 ms          │
│  23:10:12  loop:click               [standard] blocked     2.1 ms          │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Phase 4 Automatic Model-Routing Preview (Zero Extra LLM Calls)

Implemented as a pure local helper `actions.vision_task.routing_preview(goal: str = "")` using existing `core.ultron.fastpath.match()`, `core.ultron.model_select.ModelSelector`, `memory.config_manager`, and `ModelRouter.last_metrics`:

| Example Input | Complexity | Route Shown | Local / Cloud | Credential Pool |
|---|---|---|---|---|
| `"Open Notepad"` | `trivial` | `Local deterministic fastpath (open_app)` | Local (0 LLM calls) | None |
| `"Hello, how are you?"` | `conversational` | `JARVIS Gemini Live / FAST` | Cloud | `gemini_api_key` |
| `"Summarize this document"` | `moderate` | `FAST ladder` (or cached `primary_fast`) | Cloud / configured | Mode-specific |
| `"Analyze this complex problem"` | `complex` | `SMART reasoning ladder` (or cached `primary_smart`) | Cloud / configured | Mode-specific |
| `"What is on my screen?"` | `vision` | `Vision-capable FAST/SMART` + UIA/OCR | Cloud + local perception | Mode-specific |
| `"Open Notepad and write hello"` | `multistep` | `ULTRON ExecutionEngine planner` | Cloud + local UIA | `ultron_gemini_api_key` |

*(No network calls, no invented availability, and zero silent borrowing of JARVIS credentials for ULTRON.)*

---

## 4. Planned Modules & Changes

1. **New:** `gui/ultron_workspace.py` — Native PyQt6 `UltronWorkspace` widget (`SystemPulse` companion? Put `SystemPulseBar` in `gui/ultron_workspace.py` too, or keep minimal and clean: `SystemPulseBar`, `LifecycleStepper`, `UltronWorkspace`, `NavRail`).
2. **Update:** `actions/vision_task.py` — Add zero-LLM `routing_preview(text="")` and `last_route_info()` exposing real `ModelRouter.last_metrics` (never secrets).
3. **Update:** `gui/window.py`:
   - Add `SystemPulseBar` (`3px` top hairline above header).
   - Add compact persistent **`NavRail`** (`64px` wide, `JARVIS` / `ULTRON` / `Console` / `Providers` / `Settings` with `2px` active left indicator bar).
   - Wrap the center+sides JARVIS body and new `UltronWorkspace` in a **`QStackedWidget`** (`_mode_stack`: `0=JARVIS`, `1=ULTRON`) so switching is instant, non-destructive, and never restarts the app or cancels running tasks.
   - Update `_update_ultron_status()` to push live lifecycle events to both the floating pill AND `UltronWorkspace.update_status()`, and drive `SystemPulseBar`.
   - Keep `header` `_mode_chip` synced with active workspace & `ultron_enabled`.
   - Keep `on_ultron_stop`, `VisionConsoleOverlay`, and all existing signals/slots intact.
4. **Update:** `ui.py` — Expose thin thread-safe `set_workspace_mode(mode: str)` signal wrapper (optional convenience; `_workspace_mode_sig` on `MainWindow`).
5. **Preserve untouched:** `config/api_keys.json`, `core/gesture_controller.py`, `core/ultron/*` safety/stop/audit/loop logic, `providers/*`, `LICENSE`, `ultron_enabled=False` default, `manual_hardware_verified=False`.

---

## 5. Implementation Status Boundary

- **Implemented in Phase 3–5 below:** `SystemPulseBar`, `NavRail`, `LifecycleStepper`, `UltronWorkspace`, `QStackedWidget` dual-mode switch, `actions/vision_task.py:routing_preview()` / `last_route_info()`, live signal wiring, offscreen Qt screenshots.
- **Not part of this UI integration (explicitly deferred):** Continuous live video streaming, interactive desktop user-guidance spotlight overlay, semantic Playwright DSL verbs inside `loop.py`, live cloud model benchmark trials, physical hardware validation.
