# VISION — Next Phase Integration Plan (`main.py` & HUD Wiring)

**Status:** Planning document only — **DO NOT execute in Phase 6B.**  
**Precondition:** User review & explicit approval of Phase 6B reports.

---

## 1. Exact Integration Points

| File | Current State | Minimal Future Change |
|---|---|---|
| `main.py` | Runs Gemini Live loop, binds `core/confirm.py`, zero `ExecutionEngine` refs | Add lazy singleton `_get_ultron_engine()` constructed on first Mode 2 / autonomous request (keeps startup zero-cost when user stays in Mode 1 JARVIS). Pass `manual_hardware_verified=False` until Phase 4 hardware checks pass. |
| `actions/` (new thin tool `actions/vision_task.py` or opt-in mode router) | Auto-discovered by `core/action_loader.py` | Expose a single bounded tool (`run_desktop_task(goal, redirect=False)`) that runs `ExecutionEngine.run()` / `.redirect()` on a daemon worker thread, never on the Qt main thread or asyncio Live receive loop. |
| `gui/window.py` / `ui.py` | `ConfirmBanner` uses 2-arg `_show_confirm_banner(title, detail)` | Keep existing banner contract unchanged. Add optional compact status pill (mode: `JARVIS` / `ULTRON-RESTRICTED`, active step, `STOP` button calling `engine.cancel("hud_stop")`) via a new `pyqtSignal(str, str)`. |
| `providers/` & `gui/providers_panel.py` | Already auto-renders `CATALOG` entries from `providers/llm_openai.py` | Zero widget rewrite needed for `NVIDIA NIM` and `Hugging Face` — they appear automatically via `CATALOG`. Optionally add a "Run Benchmark" button later that invokes `model_select.py`. |

---

## 2. Mode Behavior (Unified Assistant)

- **MODE 1 — JARVIS (default):** Voice, Gemini Live, typed commands, existing actions (`computer_control`, `browser_control`, `open_app`, etc.). Now automatically protected by shared `safety.py`, `confirm.py` (FIFO), and `audit.py`.
- **MODE 2 — ULTRON (restricted until `F6A-18` passes):** Natural-language multi-step desktop tasks dispatched to `ExecutionEngine` on a dedicated worker thread; fastpath handles trivial single commands instantly; complex tasks stream DSL via `ModelRouter`; `StopController` watcher runs automatically per task via `acquire_watcher()`/`release_watcher()`.

---

## 3. Thread Ownership, Events & Lifecycle

- **Qt main thread:** Renders HUD status pill & `ConfirmBanner` only (receives `pyqtSignal` updates; never calls UIA/Playwright/model calls).
- **Asyncio Live thread:** Remains non-blocking; dispatches Mode 2 tasks to worker thread and immediately speaks concise progress/result via `player.request_say(...)`.
- **Engine worker thread:** Owns `input_arbitrator.lease(OWNER_ULTRON)`, calls `StopController.acquire_watcher()`, runs `ExecutionEngine.run()`, cleans up in `finally:`.
- **Shutdown hook (`main.py` exit path):** Call `engine.cancel("app_shutdown")`, `snapshotter.close()`, and `audit.get_audit_log().close()`.

---

## 4. Error, Cancellation & Rollback Strategy

- **Cancellation:** HUD `STOP`, voice `"stop"`, double-Esc, `Ctrl+Alt+G`, or mouse takeover `>40 px` → `engine.cancel()` → immediate Win32 UP release + SSE task cancel + FIFO confirmation check.
- **Rollback:** Keep Mode 2 behind a single config flag (`ultron_enabled`, default `False` until smoke-tested). Removing or disabling the flag restores 100% pure Mode 1 JARVIS with zero edits to `core/gemini.py`, `gui/overlays.py`, or `core/gesture_controller.py`.

---

## 5. Preconditions Before Enabling Unrestricted Autonomy

1. User completes and signs off all 7 physical-hardware / live checks in `F6A-18`.
2. Optional: user adds keys for desired providers (xAI, OpenRouter, NVIDIA NIM, Hugging Face) and runs live `model_select` benchmark.
3. Optional cleanup: isolate `CONFIG_FILE` in `providers._tests.py` (`F6B-NEW-01`) and decide whether to update the `MARK 56` header text in `LICENSE`.
4. Only after items 1–2 pass should `manual_hardware_verified=True` be considered under separate approval.
