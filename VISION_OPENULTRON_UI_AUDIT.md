# VISION — OpenUltron Interface Investigation & Audit (Phase 1)

**Date:** 2026-12-24  
**OpenUltron source:** `C:\Users\akhil\Downloads\OpenUltron-main\OpenUltron-main`  
**VISION source:** `C:\Users\akhil\Downloads\Mark-LVII-main`

---

## 1. OpenUltron Frontend Stack & Entry Point

| Dimension | OpenUltron Implementation | Evidence |
|---|---|---|
| Framework | **React 19.3 + TypeScript + Vite 8 + Tailwind CSS v4 + Zustand 5 + React Router 8** | `frontend/package.json` |
| Desktop shell | **Tauri 2** (Rust native shell, WebView2 on Windows, `1280×800`, min `900×600`) | `frontend/src-tauri/tauri.conf.json` |
| Entry point | `frontend/src/main.tsx` → `App.tsx` (`Routes` under `Layout.tsx`, full-screen `/ultron` outside sidebar) | `frontend/src/App.tsx:184-213` |
| Icons & motion | `lucide-react`, `motion`, CSS-only `@keyframes` (`hud-breathe`, `hud-sweep`, `hud-reticle`, `pulse-glow`, `pulse-travel`) | `frontend/src/index.css:359-550` |
| Fonts | `@fontsource-variable/geist`, CSS vars `--font-display: 'Chakra Petch', 'Space Grotesk'`, `--font-hud: 'IBM Plex Mono', 'SF Mono', 'JetBrains Mono'` | `frontend/src/index.css:62-63` |
| State-driven orb | WebGL `NeuralOrb` + 2D filament fallback driven by 16 eased floats across 10 states (`idle`, `wake`, `listen`, `easy`, `normal`, `hard`, `tool`, `speak`, `success`, `error`) | `frontend/src/lib/orbStates.ts:10-76` |

---

## 2. Layout, Navigation & Key Components

1. **Top `SystemPulse` bar (`SystemPulse.tsx`):** Fixed `3px` strip across the top edge changing color/motion by global state (`idle` muted, `inferencing` gentle pulse, `agent-active` traveling gradient).
2. **Collapsible `Sidebar` (`Sidebar.tsx`, `260px`):**
   - Collapse/expand toggle, theme cycle button, new-chat button.
   - Compact **model badge button** (displays selected model / loading spinner / `⌘K` palette cue).
   - Conversation search + scrollable conversation list.
   - Bottom nav with **`2px` left active indicator bar** (`Chat`, `Voice Mode`, `Dashboard`, `Data Sources`, `Agents`, `Logs`, `Settings`, `Get Started`).
3. **Full-screen `UltronPage` (`pages/UltronPage.tsx`):**
   - Centered reactive orb, left transcript rail, right **System / Now / Self test** cards, bottom input + hands-free/mic/stop controls.
   - Distinct accent switcher (`ultron` `#ff2a1f`, `neon` `#2f9bff`, `arc` `#3ee6ff`, `crimson` `#ff4d5e`, `gold` `#ffc247`, `emerald` `#3dffa8`, `violet` `#b388ff`).
4. **`ApprovalBell` (`ApprovalBell.tsx`):** Fixed top-right trigger with tiered risk pills (`Trivial`, `Low`, `Medium`, `High`) and approve/deny actions.
5. **`LogsPage` (`pages/LogsPage.tsx`):** Clean monospace log stream with level colors (`info`, `warn`, `error`), entry count, Copy All, and Clear.
6. **Theme tokens (`index.css:11-118`):**
   - Light and dark zinc/obsidian neutrals (`#0a0a0b`, `#121214`, `#18181b`, hairline `rgba(255,255,255,0.09)`).
   - Primary cyan accent (`#22d3ee`), amber warning (`#f5a524`), violet agent (`#b794ff`), emerald success (`#3ddc97`), coral error (`#ff6b6b`).
   - Full `prefers-reduced-motion` support (`index.css:540-550`).

---

## 3. Pure UI Concepts vs OpenUltron-Specific Backend Dependencies

| Feature | Category | Can Reuse Directly? | Notes |
|---|---|---|---|
| Zinc/obsidian neutral palette + crisp accent hierarchy | Design token | Recreate in Qt | Matches `C` palette pattern in `gui/theme.py` |
| `3px` top `SystemPulse` status bar | Visual primitive | Recreate in Qt | Tiny painted `QWidget` driven by existing state/ULTRON signals |
| Left rail with `2px` active indicator bar + model badge | Navigation pattern | Recreate in Qt | Fits VISION `MainWindow` without Tauri/React |
| 10-state eased orb telemetry concept (`orbStates.ts`) | Interaction pattern | Adapt in Qt | Wire to VISION's existing `HudCanvas` states |
| Sentence-case clean copy & subtle panel hairlines | Typography/UX | Adopt directly | Aligns with `frontend-design` skill |
| `/v1/ultron/voice`, `/v1/ultron/...`, OmniRoute, `pilot.ts`, `brain.ts` | Backend-coupled | **Do NOT adopt** | Conflicts with VISION's `core/ultron/*`, `actions/vision_task.py`, `core/gemini.py` |
| Supabase opt-in analytics, PostHog, Tauri updater | Backend-coupled | **Do NOT adopt** | Unneeded telemetry & separate runtime |
| `frontend/public/sentinel` (3D head scan) | Third-party asset | **Do NOT copy** | CC BY 3.0 Lee Perry-Smith + Three.js; VISION already has `HoloAvatar` & `Reactor3D` |
| WeSpeaker ResNet34 model | Third-party model | **Do NOT copy** | CC BY 4.0 download-at-runtime speaker model; outside UI scope |
| Tauri 2 + React 19 + Node toolchain | App framework | **Do NOT embed** | Would introduce a second desktop framework and duplicate startup/IPC complexity |

---

## 4. Comparison with VISION's Existing GUI

| Area | VISION Current Implementation | OpenUltron Inspiration | Gap / Integration Plan |
|---|---|---|---|
| Window shell (`gui/window.py`) | 3-column HUD (`_left_panel`, `_center_split` HUD/content/quiz, `_right_panel` chat/log), drawers behind gear/sliders, `QStackedWidget` for HUD/camera/video | Persistent sidebar rail, full-screen ULTRON view, single top pulse strip | Add a compact **persistent left mode rail** (`JARVIS` / `ULTRON` / `Console`) and a **`QStackedWidget`** switching the workspace cleanly between **JARVIS Mode** and **ULTRON Mode** without restarting |
| Mode control (`gui/vision_panel.py`) | Modal overlay `VisionConsoleOverlay` (`700×540`) with mode gate, 6 boolean provider badges, usage summary, redacted audit rows | Always-visible mode switch + embedded live workspace panels | Keep `VisionConsoleOverlay` for quick modal access AND add a full docked **ULTRON Workspace** (`gui/ultron_workspace.py`) displaying live lifecycle stepper, perception status, routing card, usage/budget, STOP, and redacted audit |
| Palette (`gui/theme.py`) | Strong cyan/teal-black `#00060a` / `#00d4ff` everywhere; `retheme_all_widgets()` does hex string replacement | Neutral graphite `#0a0a0b` / `#121214` / `#18181b` + subtle accent restraint | Preserve `C` hue-linked hex palette (so live re-theme keeps working!) and add tasteful semantic mode tokens (muted obsidian borders, distinct ULTRON amber/crimson accent for active Mode 2 status) |
| Typography (`gui/style.py`) | `Bahnschrift` / `Segoe UI` display, `Cascadia Mono` / `Consolas` mono, chamfered buttons | Clean sentence-case hierarchy, tabular numerals, minimal chrome | Keep `DISPLAY_FAMILIES` / `MONO_FAMILIES` (zero new fonts/downloads), use sentence-case labels in new navigation & ULTRON workspace |
| Signal bridge (`ui.py`) | Thin thread-safe `JarvisUI` emitting signals (`_state_sig`, `_log_sig`, `_ultron_status_sig`, `_content_sig`) | Event-driven UI updates from backend | Extend strictly via `pyqtSignal` on `MainWindow` + thin `JarvisUI` wrapper methods (zero Qt in `core/ultron/` or `actions/`) |

---

## 5. Licensing & Attribution Review

- **OpenUltron license:** **Apache License 2.0** (`LICENSE`, Copyright 2026 Nitish, derivative of OpenJarvis under Apache 2.0).
- **Third-party notices in OpenUltron `NOTICE`:**
  - Lee Perry-Smith head scan (`frontend/public/sentinel`): **CC BY 3.0** (NOT copied).
  - `three.js`: **MIT** (NOT copied).
  - WeSpeaker ResNet34: **CC BY 4.0** (NOT copied).
- **VISION / Mark LVII upstream license:** **CC BY-NC 4.0** (`LICENSE`, untouched).
- **Approach taken:** **Clean-room native PyQt6 recreation** of layout concepts, visual rhythm, and state indicators only — **zero OpenUltron TypeScript/Rust/CSS files, zero images/icons/binaries, and zero backend services copied**. No new Python or Node dependencies added. Design inspiration is credited in code comments and this report.
