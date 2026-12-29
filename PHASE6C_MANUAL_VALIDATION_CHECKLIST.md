# VISION — Phase 6C Manual Validation Checklist

Complete each check on the real Windows 11 desktop before considering `manual_hardware_verified=True`:

1. **Startup & rollback (`ultron_enabled=False`):**
   - Launch `main.py`. Verify normal JARVIS voice/HUD works, status pill stays hidden, and `vision_task` refuses with `"ULTRON mode is disabled"`.
2. **Physical double-Esc stop:**
   - Enable `ultron_enabled=true` (restricted mode), run a multi-step Notepad typing task, press physical `Esc` twice within `1.0 s`.
   - **Pass criteria:** Typing halts immediately, no modifier keys stuck, status pill shows `CANCELLED`, audit log contains `emergency_stop`.
3. **Physical `Ctrl+Alt+G` stop:**
   - With AirControl disabled, press `Ctrl+Alt+G` during an active task.
   - **Pass criteria:** Immediate stop, held mouse/keyboard released.
4. **Physical mouse takeover (`>40 px`):**
   - Move mouse sharply during an active task. Verify immediate stop AND no false self-trigger during automation cursor moves.
5. **HUD `STOP` button & FIFO confirmation banner:**
   - Click `STOP` on the top pill during an active task → halts immediately.
   - Trigger a `[FIRM]` action (e.g., `shift+delete` hotkey or checkout click), speak `"yes"` → **must NOT approve**; press HUD `CONFIRM` / `CANCEL` → behaves as chosen.
6. **Live Playwright password / redirect / SPA swap:**
   - Verify `input[type=password]` is refused unconditionally; redirect page mid-confirmation → cancels as stale; swap button label on same URL → cancels as stale.
7. **UAC / elevated-window boundary:**
   - Trigger a UAC prompt while non-elevated; verify physical mouse/keyboard remain fully responsive and ULTRON fails gracefully.
8. **Optional live 5-provider benchmark:**
   - Add desired optional API keys via Settings → Engine & Providers, run bounded read-only trials via `core.ultron.model_select`, verify `memory/model_selection.json` selects `primary_fast`, `primary_smart`, and `fallback`.
