# VISION — Phase 6C Cancellation & Lifecycle Report

**Date:** 2026-12-24

## 1. Real Local HTTP SSE Cancellation Measurement (`F6A-04`)

- **Test setup:** Real TCP `ThreadingHTTPServer` bound to `127.0.0.1:0` serving `text/event-stream` via `OpenAICompatLLM` + `httpx.AsyncClient` + `ModelRouter.stream_async_provider()`.
- **Sequence:** Chunk 1 (`"hello "`) delivered → server blocked on chunk 2 emitting keepalives → `gen.cancel()` called on separate thread.
- **Measured result (`py -3.13`):**
  - `cancel_cleanup_ms = 1.472 ms` *(monotonic clock from `gen.cancel()` to pump-thread exit)*
  - `total_ms = 178.448 ms` *(includes server setup, chunk 1 receive, 30 ms wait, cancel, teardown)*
  - `disconnected = True` *(server observed real socket write exception / client close)*
  - `leaked ultron-prov-stream threads = 0`
  - Repeated 3× cancellation: idempotent (`second gen.cancel() == False`).
- **Scope boundary:** This verifies **local HTTP transport cancellation**. Live external-provider cancellation (Gemini REST, xAI, OpenRouter, NVIDIA NIM, Hugging Face) remains unverified until authorized live testing.

## 2. Unified Cancellation Convergence

All cancellation sources converge onto `actions/vision_task.cancel_active_task(reason)` → `ExecutionEngine.cancel()` → `ModelRouter.cancel_active()` + `StopController.trigger()` → Win32 input release + `input_arbitrator` release + pending ULTRON confirmation cancellation:
- HUD `STOP` button (`gui/window.py` → `on_ultron_stop` → `main.py:_on_ultron_stop`)
- Voice stop / programmatic cancel
- Double-Esc, `Ctrl+Alt+G`, mouse takeover `>40 px` (`StopController` ref-counted watcher)
- Application exit (`main.py:_stop_engines()` → `shutdown_ultron(timeout_s=3.0)`)

## 3. Deterministic 10-Step Shutdown (`actions/vision_task.py:shutdown_ultron`)

Verified via `test_shutdown_ultron_is_idempotent_and_cleans_resources`:
- Idempotent across repeated calls.
- Worker join bounded to `timeout_s=3.0` (never hangs indefinitely).
- `AuditLog.close()` skipped cleanly if worker failed to exit within timeout, preventing write-after-close crashes (`active_resources` reports `"audit_db_kept_open_for_active_worker"`).
- `Snapshotter`, router stream, `input_arbitrator` lease, and `StopController` watcher all cleaned up safely even if one step raises.

## 4. Remaining Limitations

- Live external-network proxy/CDN buffering behavior on cancellation is untested.
- `GetAsyncKeyState` cannot intercept secure-desktop/UAC prompts when non-elevated.
