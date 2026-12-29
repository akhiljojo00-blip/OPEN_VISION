# VISION — Architecture and Credential Audit (Part A)

**Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Python runtime:** `3.13.17` (`py -3.13`)  
**Scope:** Pre-change read-only source & runtime audit of credential paths, model routing, LLM vs deterministic execution, quota-leak risks, and audit-DB evidence. **No secret values, API keys, tokens, or private prompts are reproduced in this report.**

---

## 1. Executive Summary

| Finding | Status / Evidence |
|---|---|
| JARVIS voice credential | `gemini_api_key` (DPAPI-encrypted) via `main.py:339-340` → `memory.config_manager.get_gemini_key()` |
| ULTRON planning credential (pre-Part B) | **SHARED** — `core/ultron/router.py:220,382,433,442,444` calls `core.gemini.api_key()` / `core.gemini.client()`, which read the exact same `gemini_api_key` |
| OpenAI-compat Gemini adapter | **SILENT SHARE** — `providers/llm_openai.py:376-377` falls back to `get_gemini_key()` when its own `api_key` field is blank |
| Separate usage / budget enforcement | **NOT PRESENT** — `RouteMetrics` is in-memory only; no persistent per-mode usage ledger, rate limit, token limit, or spend cap exists |
| Verification LLM calls | **NONE** — `core/ultron/verify.py` is 100% local (64×40 grayscale pixel diff, UIA signature, dialog/window delta, element revalidation) |
| Did Notepad testing use `ExecutionEngine`? | **NO** — `memory/ultron_audit.db` has **0** `loop:*` and **0** `fastpath:*` events; desktop actions ran via legacy `computer_control:*` (`mode='jarvis'`) |
| Production `config/api_keys.json` flag | Currently `ultron_enabled: True` on disk (user-toggled). **Code default remains `False`**; this audit did **not** modify `config/api_keys.json` |
| `manual_hardware_verified` | Hardcoded `False` in `actions/vision_task.py:130` (`ExecutionEngine(..., manual_hardware_verified=False)`) |

---

## 2. Current Credential Flow Map (Pre-Isolation)

### 2.1 JARVIS Voice & Legacy Tools
- **Voice session (Gemini Live):** `main.py:339-340` (`_get_api_key()`) calls `memory.config_manager.get_gemini_key()`, reading `gemini_api_key`.
- **One-shot Gemini helper:** `core/gemini.py:385-386` (`api_key()`) caches `memory.config_manager.get_gemini_key()`.
- **Direct legacy callers of `get_gemini_key()` (from codebase scan):**
  - `actions/code_helper.py:26-27`
  - `actions/computer_control.py:65-66` (used by `_screen_find()` at `L545` via `gemini.call(..., tier=gemini.FAST)`)
  - `actions/computer_settings.py:45-46`
  - `actions/desktop.py:29-30`
  - `actions/dev_agent.py:33-34`
  - `actions/file_processor.py:33-34`
  - `actions/flight_finder.py:23-24`
  - `actions/web_search.py:78-79`
  - `actions/youtube_video.py:62-63`
  - `dashboard/server.py:75-78`
  - `gui/vision_panel.py:43` (boolean readiness check only)
  - `providers/llm_openai.py:376-377` (silent fallback when `openai_compat@gemini` has no key)

### 2.2 ULTRON Mode 2 Planning (Pre-Part B Defect)
- `actions/vision_task.py:119-131` creates `ModelRouter(selector=ModelSelector())` with no independent credential or budget policy.
- `core/ultron/router.py`:
  - `_stream_gemini_rest()` (`L220`) calls `gemini.client(timeout_ms=self.timeout_ms)` → uses `gemini.api_key()` (`gemini_api_key`).
  - `_stream_live_tail()` (`L382`) calls `gemini._live_call(..., gemini.api_key())` → consumes the **same Live API quota pool** as JARVIS voice.
  - `stream_text()` (`L433,442,444`) gates availability on `gemini.api_key()`.
  - `_stream_provider()` (`L356`) reads global `get_provider_config(pid)`, which inherits `get_gemini_key()` if `pid == "openai_compat@gemini"` with a blank key.

### 2.3 Current Config Schema (Booleans Only — No Values)
- `assistant_name`: `'VISION'`, `user_name`: `'AKHIL'`
- `gemini_api_key`: `<set=True, dpapi=True>`
- `ultron_enabled`: `True` *(on disk; code default in `memory/config_manager.py:1012` is `False`)*
- `providers.mode`: `'gemini'`, `sidecar`: `''`, `sidecar_first`: `False`, `coding`: `''`
- `providers.creds`: `openai_compat@minimax` (`set=False`), `openai_compat@gemini` (`set=False`), `whisper@local` (`set=False`)
- `xai`, `openrouter`, `nvidia`, `huggingface`: no stored entries yet
- `plugin_config.aircontrol.enabled_on_startup`: `False`

> **Important Google Cloud Quota Rule:**  
> Creating a second Gemini API key inside the **same Google Cloud project** does **not** create an independent quota pool — Google enforces RPM/TPM/RPD quotas at the **project** level. To genuinely isolate JARVIS and ULTRON quotas, the user must generate `ultron_gemini_api_key` in a **separate Google Cloud project**.

---

## 3. Model Routing Inventory (FAST / SMART / LIVE / SEARCH)

| Tier | Source | Exact Rung Order |
|---|---|---|
| Voice conversation (`LIVE_MODELS`) | `core/gemini.py:199-202` | `models/gemini-3.1-flash-live-preview` → `models/gemini-2.5-flash-native-audio-preview-12-2025` |
| `FAST` (`core.gemini`) | `core/gemini.py:168-173` | `LIVE` → `gemini-3.5-flash-lite` → `gemini-flash-lite-latest` → `gemini-3.1-flash-lite` → `gemini-3.5-flash` → `gemini-3.6-flash` → `gemini-3.8-flash` → `gemini-flash-latest` → `gemini-3-flash-preview` → `gemini-2.5-flash-lite` → `gemini-2.5-flash` |
| `SMART` (`core.gemini`) | `core/gemini.py:174-179` | `LIVE` → `gemini-3.5-flash` → `gemini-3.8-flash` → `gemini-3.6-flash` → `gemini-flash-latest` → `gemini-3.7-flash` → `gemini-3.5-flash-lite` → `gemini-flash-lite-latest` → `gemini-3.1-flash-lite` → `gemini-3-flash-preview` → `gemini-2.5-flash` → `gemini-2.5-flash-lite` |
| `SEARCH` (`core.gemini`) | `core/gemini.py:182-183` | REST-only (`gemini-3.5-flash`, `gemini-flash-latest`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`) |
| `ModelRouter` (ULTRON) | `core/ultron/router.py:153-180` | Reorders **REST + configured `prov:`** ahead of `LIVE` tail; optional `ModelSelector` promotes ≤2 benchmarked rungs (`memory/model_selection.json` currently absent/unbenchmarked) |

---

## 4. Deterministic Local Paths vs LLM-Calling Paths

| Module | Calls LLM? | Notes |
|---|---|---|
| `core/ultron/fastpath.py` | **No (0 calls)** | 19 anchored regex patterns (apps, scroll, tabs, window switch, media, volume) |
| `actions/open_app.py` | **No (0 calls)** | Shell-free `Popen` / `os.startfile` / Start Menu fallback + process polling |
| `actions/browser_control.py` | **No (0 calls)** | Playwright DOM/ARIA actions + safety/revalidation |
| `core/screenact.py` | **No (0 calls)** | Win32 / PyAutoGUI actuation with halt checks |
| `core/screenview.py` | **No (0 calls)** | Bulk-cached UIA scan + BFS fallback |
| `core/ultron/perception.py` | **No (0 calls)** | `TimedUiaWorker`, resident PowerShell `Windows.Media.Ocr`, `Snapshotter` |
| `core/ultron/verify.py` | **No (0 calls)** | 64×40 grayscale `thumb_diff`, `wait_for_settle`, `settle_signature`, dialog/window delta, `revalidate_element` |
| `core/ultron/safety.py` | **No (0 calls)** | Heuristic + context classifier, secret redaction, prompt-injection detection |
| `core/ultron/vision_fallback.py` | **No (0 calls)** | Set-of-Marks drawing & validated bbox resolution |
| `core/ultron/audit.py` | **No (0 calls)** | Local SQLite WAL log (`memory/ultron_audit.db`, cap 5,000) |
| `core/ultron/stop.py` | **No (0 calls)** | Win32 key/cursor polling watcher & UP input release |
| `actions/computer_control.py` | **Conditional** | `_screen_find()` (`L545`) calls `gemini.call(..., tier=gemini.FAST)` using `gemini_api_key` |
| `core/ultron/loop.py` | **When not fastpath** | Calls `ModelRouter.stream_text()` (`TIER_FAST` default, escalates to `TIER_SMART` on recovery) |
| `main.py` | **Yes** | Gemini Live voice/text conversation |

---

## 5. Fallback Quota Leak & Unnecessary-LLM Findings

1. **ULTRON shares JARVIS's Gemini key (`gemini_api_key`):** Any ULTRON planning loop consumes the same project's REST and Live quotas as JARVIS voice.
2. **ULTRON tail fallback to `gemini.LIVE`:** `router.py:157,382` silently falls back to throwaway Live API sessions using `gemini.api_key()`, competing with JARVIS voice's Live session pool.
3. **Silent key inheritance in `OpenAICompatLLM`:** `providers/llm_openai.py:376-377` silently copies `get_gemini_key()` when `openai_compat@gemini` has an empty `api_key`.
4. **No explicit fallback policy:** If an ULTRON credential is missing or exhausted, there is no config flag forbidding fallback to the JARVIS credential or to an unapproved paid provider.
5. **No persistent usage ledger or budget limits:** `RouteMetrics` is discarded after each call; token counts (when reported), errors, retries, fallbacks, latency, and estimated costs are not persisted or capped per mode.
6. **Legacy `_screen_find()` bypass:** `actions/computer_control.py:545` calls `gemini.call()` with no budget check and no UIA-first shortcut.
7. **Unanchored phrasings bypass `fastpath`:** Because `fastpath.match()` is strictly anchored to single-clause commands, compound requests (e.g., `"open Notepad and type hello"`) or slight conversational variants go to the LLM.

---

## 6. Did the Notepad Test Use `vision_task.py` and `ExecutionEngine`?

Read-only inspection of `memory/ultron_audit.db` (`audit_events`, **98 total rows**):

| Action Type | Count | Origin / Mode |
|---|---:|---|
| `confirm:*` (various test/browser confirms) | 53 | `core.confirm` / `confirm` |
| `browser:click`, `browser:smart_click`, `browser:press`, `browser:close_tab` | 19 | `browser_control` |
| `computer_control:click` | 13 | `computer_control` / `jarvis` |
| `computer_control:type` | 6 | `computer_control` / `jarvis` |
| `computer_control:close_app` | 6 | `computer_control` / `jarvis` |
| `computer_control:clear_field` | 1 | `computer_control` / `jarvis` |
| **`loop:*` (`ExecutionEngine`)** | **0** | *(none recorded)* |
| **`fastpath:*`** | **0** | *(none recorded)* |

**Conclusion:** The recorded live Notepad/desktop operations went through **legacy JARVIS `actions/computer_control.py`** (`mode='jarvis'`), **not** through `actions/vision_task.py` / `core/ultron/loop.py` (`ExecutionEngine`).

---

## 7. Baseline File SHA-256 Hashes (Recorded Before Part B Edits)

| File | SHA-256 |
|---|---|
| `config/api_keys.json` | `8CFC683CBC1883156A5714E8BA4DCD69D4FDFEF48BA1AC0ED3B7A103D8F814F7` |
| `config/api_keys.json.bak` | `8CFC683CBC1883156A5714E8BA4DCD69D4FDFEF48BA1AC0ED3B7A103D8F814F7` |
| `core/gesture_controller.py` | `9FFD634D7EA3072A996B0354A61B7AA421E9C257BCE3F323FA85CF588CD04421` |
| `ui.py.bak` | `C76CEE3D2FD0870ED78F8FBB375C7718E78A6E1634726B567B411577B2FC47C4` |
| `gui/window.py.bak` | `A92F6AE7697B306C12D3630F01AE5661BAAD8FC7269EF5E4EE324D999561A254` |
| `memory/ultron_audit.db` | `2C93C2320AC240F6D72A56248DEE485E69A168B931422E0B00D4FC811A3814C8` |
| `LICENSE` | `46089D78B1244DC7080E7DA468E1C63C5A8CFE70C10B75870109C6E6D7458E6F` |

*(Note: `config/api_keys.json` hash changed outside our edits prior to this task; it will remain untouched during Parts B–F.)*

---

## 8. Remediation Design Implemented in Part B

1. Add DPAPI-protected `ultron_gemini_api_key` (`get_ultron_gemini_key()` / `set_ultron_gemini_key()`) to `memory/config_manager.py`. `_is_credential_key()` already matches `*_api_key`, so DPAPI encrypts it automatically with zero plaintext fallback.
2. Add explicit `ultron_fallback_policy` (`allow_jarvis_key=False`, `allow_live_tail=False`, `allowed_providers=[]`) — **default deny** silent fallback to JARVIS's credential or Live pool.
3. Add configurable per-mode `usage_budgets` (`jarvis` and `ultron`: `enabled`, `max_requests_per_min`, `max_requests_per_day`, `max_tokens_per_day`, `max_estimated_cost_usd_per_day`).
4. Add `core/ultron/usage.py` — thread-safe SQLite rolling ledger (`memory/vision_usage.db`, injectable path for tests) recording only reported token counts (nullable when absent, never invented), latency, retries, fallbacks, routing reason, task ID, error, and clearly labeled estimated cost when pricing is known.
5. Update `core/gemini.py` with mode-aware key resolution (`mode="jarvis"` default preserves legacy behavior; `mode="ultron"` NEVER silently reads `gemini_api_key` unless explicitly permitted).
6. Update `providers/llm_openai.py` so `allow_jarvis_fallback=False` prevents `OpenAICompatLLM` from silently inheriting `get_gemini_key()` when used for ULTRON.
7. Update `core/ultron/router.py` to enforce ULTRON credential isolation, explicit fallback policy, budget checks before dispatch, and persistent usage recording on success, failure, and cancellation.
8. Update `actions/vision_task.py` to pass `task_id` into ULTRON execution and surface clear unavailable/budget messages without touching JARVIS quota.
9. Update `gui/vision_panel.py` to display boolean-only `JARVIS key` and `ULTRON key` readiness plus independent per-mode usage/budget summaries (never displaying secret values).
