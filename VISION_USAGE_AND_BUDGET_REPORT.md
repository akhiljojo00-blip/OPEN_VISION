# VISION — Credential Isolation, Usage & Budget Report (Part B)

**Date:** 2026-12-24  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Scope:** Independent DPAPI-backed JARVIS and ULTRON credentials, explicit fallback policy (default deny), SQLite per-mode usage ledger, configurable rate/token/estimated-cost caps, and GUI boolean readiness visibility. **No secret values are stored in logs, GUI labels, or reports.**

---

## 1. Credential Isolation Architecture

| Setting Key (DPAPI-protected) | Mode | Helper API | Default | Fallback Behavior |
|---|---|---|---|---|
| `gemini_api_key` | JARVIS (`mode="jarvis"`) | `get_gemini_key()` / `save_api_keys()` | Existing user value (untouched) | Unchanged legacy behavior |
| `ultron_gemini_api_key` | ULTRON (`mode="ultron"`) | `get_ultron_gemini_key()` / `set_ultron_gemini_key()` | `None` (unset) | **NO silent fallback** to `gemini_api_key` |
| `ultron_fallback_policy` | ULTRON | `get_ultron_fallback_policy()` / `save_ultron_fallback_policy()` | `allow_jarvis_key=False`, `allow_live_tail=False`, `allowed_providers=[]` | Explicit opt-in only |

### Protection Mechanics
- **DPAPI Encryption:** `_is_credential_key("ultron_gemini_api_key")` returns `True` automatically (`*_api_key` rule in `memory/config_manager.py:130`), preserving fail-closed Windows DPAPI encryption with zero plaintext fallback.
- **Zero Silent Borrowing in `core/gemini.py`:**
  - `ultron_api_key()` reads strictly `get_ultron_gemini_key()` with its own cache (`_cached_ultron_key`).
  - `resolve_key_for_mode("ultron", allow_jarvis_fallback=False)` returns `""` when `ultron_gemini_api_key` is unset.
  - `client(..., mode="ultron")` raises `RuntimeError("no ULTRON Gemini API key is configured...")` rather than borrowing `gemini_api_key`.
  - `call(..., mode="ultron")` removes `gemini.LIVE` unless `allow_live_tail=True`, and filters `prov:` rungs through `allowed_providers`.
- **Zero Silent Borrowing in `providers/llm_openai.py`:**
  - `OpenAICompatLLM` now honors `allow_jarvis_fallback` (default `True` for legacy JARVIS pipeline compatibility; `ModelRouter._stream_provider()` explicitly passes `allow_jarvis_fallback=bool(policy["allow_jarvis_key"])`).
- **Zero Silent Borrowing in `core/ultron/router.py`:**
  - `ModelRouter(..., mode="ultron")` enforces `ultron_fallback_policy` on ladder construction, `ModelSelector` promoted rungs, `preferred_model`, REST/Live dispatch, and provider dispatch.
  - When `ultron_gemini_api_key` is unset and no allowed provider is configured, `stream_text()` records `routing_reason="credential_missing"` in the usage ledger and returns a clear unavailable error without making any network call or touching JARVIS's quota.
- **GUI Privacy (`gui/vision_panel.py`):**
  - Displays separate boolean badges: `JARVIS: ready|unset` and `ULTRON: ready|unset`, plus `xAI`, `OpenRouter`, `NVIDIA`, `HF`.
  - Never displays API keys, partial prefixes, lengths, or prompts.

---

## 2. Critical Google Cloud Quota Rule

> **A second Gemini API key created inside the SAME Google Cloud project does NOT create an independent quota pool.**  
> Google enforces RPM, TPM, and RPD limits per **project**. To give ULTRON genuinely separate quota from JARVIS voice:
> 1. Create a **new Google Cloud project** (or select a different project).
> 2. Generate a Gemini API key inside that separate project.
> 3. Store it via `memory.config_manager.set_ultron_gemini_key("<key>")` (DPAPI-encrypted at rest in `config/api_keys.json`).
>
> **Status on disk right now:** This task did **not** modify `config/api_keys.json`. `ultron_gemini_api_key` is currently **unset**, so live cloud ULTRON calls will cleanly refuse with `credential_missing` until you configure an independent project key (or explicitly opt into `ultron_fallback_policy`).

---

## 3. Independent Per-Mode Usage Ledger (`core/ultron/usage.py`)

- **Storage:** SQLite WAL database `memory/vision_usage.db` (rolling cap `20,000` rows; injectable `db_path` for isolated tests).
- **In-memory fallback:** Thread-safe `deque` per mode keeps rate/request/token/cost limits enforced if SQLite open/read/write fails.
- **Recorded fields (`usage_events` table):**
  - `ts`, `mode` (`jarvis` | `ultron`), `task_id`, `provider`, `model`
  - `input_tokens`, `output_tokens`, `total_tokens` *(nullable `INTEGER` — **never invented** when a provider omits usage metadata)*
  - `latency_ms`
  - `estimated_cost_usd`, `cost_is_estimate` *(populated **only** when both token counts and a verified published rate exist; otherwise `NULL` / `0`)*
  - `retry_count`, `fallback_count`, `routing_reason`, `cancelled`, `error` *(redacted via `core.ultron.safety.redact()`)*
- **What is NOT stored:** Prompts, completions, screenshots, clipboard data, raw HTTP bodies, or credentials.

### Published Approximate Pricing Table (USD per 1M tokens)
Only verified published rates are included; preview/unlisted aliases (e.g., `gemini-3.5-flash-lite`, custom endpoints) intentionally report `estimated_cost_usd = NULL` rather than fabricating numbers:

| Model | Input / 1M | Output / 1M | Label |
|---|---:|---:|---|
| `gemini-2.5-flash` | $0.30 | $2.50 | Estimate |
| `gemini-2.5-flash-lite` | $0.10 | $0.40 | Estimate |
| `gemini-2.0-flash` | $0.10 | $0.40 | Estimate |
| `gemini-2.0-flash-lite` | $0.075 | $0.30 | Estimate |

---

## 4. Default Per-Mode Budget Configuration (`usage_budgets`)

| Limit | `jarvis` default | `ultron` default | Meaning of `0` |
|---|---:|---:|---|
| `enabled` | `True` | `True` | Disable enforcement |
| `max_requests_per_min` | `60` | `20` | Unlimited |
| `max_requests_per_day` | `1000` | `200` | Unlimited |
| `max_tokens_per_day` | `0` | `500,000` | Report-only (no cutoff) |
| `max_estimated_cost_usd_per_day` | `0.0` | `$1.00` | Report-only (no cutoff) |

### Limit-Hit Behavior
- Checked **before** dispatching any LLM call in both `core/gemini.py:call()` and `core/ultron/router.py:stream_text()`.
- When exceeded: returns safely with `budget_blocked=True` and logs a `routing_reason='budget_blocked'` event (**excluded** from counting as an extra dispatched request so budgets do not self-lock on retries).
- Never silently switches to another provider or borrows the other mode's credential.

---

## 5. Modified / Added Files in Part B

- Added: [usage.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/core/ultron/usage.py)
- Updated: [config_manager.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/memory/config_manager.py)
- Updated: [gemini.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/core/gemini.py)
- Updated: [llm_openai.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/providers/llm_openai.py)
- Updated: [router.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/core/ultron/router.py)
- Updated: [loop.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/core/ultron/loop.py)
- Updated: [vision_task.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/actions/vision_task.py)
- Updated: [vision_panel.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/gui/vision_panel.py)
- Updated: [__init__.py](file:///c:/Users/akhil/Downloads/Mark-LVII-main/core/ultron/__init__.py)

*(Verification results are recorded in the final test pass and `VISION_USAGE_AND_BUDGET_REPORT.md` reflects only implemented & tested behavior.)*
