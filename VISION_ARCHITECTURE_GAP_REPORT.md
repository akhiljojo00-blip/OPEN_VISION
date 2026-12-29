# VISION — Architecture Gap Audit Report (Part C)

**Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Hardware:** Windows 11 Home, Intel Core i5-13420H, 16 GB RAM, NVIDIA RTX 2050 (4 GB VRAM)  
**Allowed Statuses:**
- `IMPLEMENTED AND VERIFIED`
- `IMPLEMENTED BUT NOT VERIFIED`
- `PARTIALLY IMPLEMENTED`
- `NOT IMPLEMENTED`
- `NOT PRACTICAL ON CURRENT HARDWARE`

---

## 1. Reference Comparison Matrix

### 1.1 JARVIS Mark LVII Reference
| Capability | Status | Source & Test Evidence |
|---|---|---|
| Gemini Live voice assistant | `IMPLEMENTED BUT NOT VERIFIED` | `main.py` Live session path preserved; not live-tested in offline audit |
| Typed commands & legacy desktop actions | `IMPLEMENTED AND VERIFIED` | `main.py` `_on_text_command`, `actions/{open_app,computer_control,browser_control}.py`; `memory/ultron_audit.db` shows live `computer_control:*` calls |
| Existing HUD & overlays | `IMPLEMENTED AND VERIFIED` | `gui/window.py`, `gui/overlays.py`, `gui/vision_panel.py`; verified via `QT_QPA_PLATFORM=offscreen` smoke test |
| Five-provider OpenAI-compat catalog | `IMPLEMENTED BUT NOT VERIFIED` | `providers/llm_openai.py` includes `gemini`, `xai`, `openrouter`, `nvidia`, `huggingface`; only `gemini_api_key` is currently configured on disk |
| AirControl hand gestures | `IMPLEMENTED BUT NOT VERIFIED` | Frozen optional feature (`core/gesture_controller.py`, `enabled_on_startup=False`); excluded from mandatory gates |

### 1.2 OpenUltron Reference
| Capability | Status | Source & Test Evidence |
|---|---|---|
| Deterministic zero-LLM fastpaths | `IMPLEMENTED AND VERIFIED` | `core/ultron/fastpath.py` (19 anchored patterns); 0 LLM calls verified |
| Typed streaming DSL & prose splitter | `IMPLEMENTED AND VERIFIED` | `core/ultron/dsl.py` (`StreamSplitter`, 9 verbs, leak muting); automated tests passing |
| Local / cloud model routing & selection | `IMPLEMENTED BUT NOT VERIFIED` | `core/ultron/router.py` + `core/ultron/model_select.py`; mock/local SSE verified; `memory/model_selection.json` not yet populated with live provider trials |
| Independent per-mode credentials & budgets | `IMPLEMENTED AND VERIFIED` | `memory/config_manager.py` (`ultron_gemini_api_key`, `ultron_fallback_policy`, `usage_budgets`) + `core/ultron/usage.py`; verified by isolated tests *(user has not yet provisioned a second GCP project key)* |
| Desktop automation (UIA + fallback) | `IMPLEMENTED AND VERIFIED` | `core/screenview.py`, `core/screenact.py`, `core/ultron/perception.py` (`TimedUiaWorker` + resident `Windows.Media.Ocr`) |
| Browser automation (Playwright) | `PARTIALLY IMPLEMENTED` | `actions/browser_control.py` supports DOM/ARIA, password refusal, URL+SPA `_element_fingerprint()` revalidation; `ExecutionEngine` DSL currently invokes `browser_control` only for `open "https://..."`, not semantic DOM form verbs |
| Safety, consent, audit & emergency stop | `IMPLEMENTED AND VERIFIED` | `core/ultron/safety.py`, `core/confirm.py`, `core/ultron/audit.py`, `core/ultron/stop.py` (automated tests pass; physical hardware stop checks remain pending user validation) |
| Local heavy VLM/LLM desktop agent | `NOT PRACTICAL ON CURRENT HARDWARE` | RTX 2050 (4 GB VRAM) cannot host concurrent vision + planning LLMs alongside desktop/OCR workloads; small single text-only models (1.5B–3B) may run slowly via Ollama but are not configured |

### 1.3 Nūs Companion Reference
| Capability | Status | Source & Test Evidence |
|---|---|---|
| Snapshot + OCR coordination | `IMPLEMENTED AND VERIFIED` | `core/ultron/perception.py` (`Snapshotter`, `TimedUiaWorker`, resident PowerShell `Windows.Media.Ocr`) |
| Visual element annotation (Set-of-Marks) | `PARTIALLY IMPLEMENTED` | `core/ultron/vision_fallback.py` draws numbered bounding boxes and resolves validated marks for the **model**, but does **not** project them as an interactive desktop guide overlay for the **human user** |
| On-screen step-by-step user pointing/guidance | `NOT IMPLEMENTED` | No transparent always-on-top spotlight/arrow overlay guiding the user step by step on their desktop |
| Consent & sensitive-field refusal | `IMPLEMENTED AND VERIFIED` | `core/confirm.py` (`standard` vs HUD-only `firm`, target hash + revalidation) and `safety.sensitive_target()` / `browser_control.py` password refusal |
| Foreground-window restriction & wrong-window guard | `IMPLEMENTED AND VERIFIED` | `safety.is_wrong_window()`, `verify.detect_window_change()`, `MarkMap.resolve()` hwnd/title check |
| Local DPAPI secrets (no fail-open plaintext) | `IMPLEMENTED AND VERIFIED` | `memory/config_manager.py` `_dpapi_protect()` refuses plaintext fallback on encryption error *(note: user-scope DPAPI does not defend against malware running under the same Windows account)* |
| Local offline speech stack (STT/TTS) | `NOT IMPLEMENTED` | Optional `whisper@local` config block exists without configured backend/models; voice relies on Gemini Live |

### 1.4 Skydive-Inspired Real-Time Design
| Capability | Status | Source & Test Evidence |
|---|---|---|
| Continuous live desktop video perception | `NOT IMPLEMENTED` | Current design uses **snapshot-based + speculative `kick()`** perception (`core/ultron/perception.py`), **not** continuous Windows Graphics Capture / DXGI live video streaming to the model |
| Streaming action dispatch before full reply | `IMPLEMENTED AND VERIFIED` | `core/ultron/dsl.py:StreamSplitter` + `core/ultron/loop.py` execute complete DSL lines incrementally as SSE chunks arrive |
| Real-time interruption during streaming | `PARTIALLY IMPLEMENTED` | Verified against a real local TCP HTTP SSE server (`127.0.0.1:0`, ~1.04 ms cleanup in Phase 6C). **Not yet verified against live external cloud provider endpoints** |
| User takeover / emergency stop | `IMPLEMENTED BUT NOT VERIFIED` | Double-Esc, mouse takeover (>40 px), Ctrl+Alt+G, and HUD/voice STOP are implemented and unit-tested; **physical hardware validation (`manual_hardware_verified=False`) is still pending** |
| On-screen collaborative guidance while user acts | `NOT IMPLEMENTED` | No live visual coach overlay observing user progress continuously |
| Independent outcome verification (zero extra LLM) | `PARTIALLY IMPLEMENTED` | `core/ultron/verify.py` verifies pixel change, settle state, dialogs, window changes, and element drift without extra LLM calls, returning `changed_unverified` rather than semantic goal-success proof |

---

## 2. Deep-Dive Answers on Key Questions

1. **Is perception snapshot-based or continuous?**  
   **Snapshot-based with speculative `kick()` and frame deduplication (`200 ms`).** It is fast and cheap for RTX 2050 / 16 GB RAM, not continuous live video.
2. **Can VISION point to screen elements and guide the user?**  
   It can compute Set-of-Marks boxes internally (`vision_fallback.py`) for model fallback clicking, **not** visually highlight controls on-screen to coach the human user.
3. **Do Playwright DOM and Windows UI Automation cooperate?**  
   Partially. `ExecutionEngine` routes `open "https://..."` to `browser_control` (`go_to`) and desktop interactions to UIA/ScreenAct, but the 9-verb DSL does **not** yet expose semantic browser DOM commands (`click_selector`, `fill_field`, `read_dom`) directly inside `loop.py`.
4. **Is execution independently verified?**  
   For state changes, `verify.py` deliberately reports `changed_unverified` (never fake `success`). Full independent oracle verification (e.g., reading back Notepad text or DOM value) exists in `screenact.type_text(verify=True)` and in `VISION-EVAL` (Part D), not generally for arbitrary goals.
5. **Does interruption work during real provider streaming?**  
   Verified on a real local `127.0.0.1:0` HTTP SSE server (client closes socket, `asyncio.Task` cancelled, zero orphan threads). External internet provider cancellation (TLS/CDN buffering) remains **unverified** until live pilot testing.
6. **Are local models practical on i5-13420H / 16 GB RAM / RTX 2050 4 GB?**  
   **Not for concurrent multimodal desktop agents.** A single 4-bit 1.5B–3B text model can fit in 4 GB VRAM for simple classification/DSL experiments, but vision + reasoning + OCR simultaneously will thrash CPU/RAM and hurt responsiveness relative to cloud Flash-Lite models.
7. **Are mode-specific credentials and budgets genuinely isolated?**  
   **Yes, in code (implemented in Part B).** `ultron_gemini_api_key` is independent, `ultron_fallback_policy` defaults to deny silent fallback to JARVIS's key/Live pool, and `core/ultron/usage.py` tracks and enforces separate per-mode budgets.
   *Operational note:* Live ULTRON cloud calls remain blocked until the user provides an API key from a **separate Google Cloud project**.

---

## 3. Highest-Leverage Remaining Gaps (Not Implemented Here by Scope)

1. Expose bounded semantic Playwright DOM actions (`fill`, `click_role`, `get_text`) inside the ULTRON DSL so web tasks avoid screenshot/coordinate fallback.
2. Add an optional transparent Qt click-through **guidance overlay** (`vision_fallback.MarkMap` → user-visible highlight ring) if Nūs-style interactive coaching is desired.
3. Complete the **Phase 6D physical hardware safety checklist** so `manual_hardware_verified` can be evaluated by the user.
4. Provision a separate Google Cloud project key for `ultron_gemini_api_key` before running the live cloud pilot proposed in Part D.
