# VISION — Phase 6B Five-Provider Architecture & Benchmark Report

**Date:** 2026-12-24  
**Scope:** Architecture, integration status, capability matrix, and offline selection verification. **No unapproved live API spend was performed.**

---

## 1. Five-Provider Ecosystem Matrix

All five ecosystems share the single existing adapter (`providers/llm_openai.py`) and single router (`core/ultron/router.py`). No second router or credential store was added.

| Provider | Catalog ID | Verified OpenAI-Compat Base URL | Auth | Streaming SSE | Usage Tokens | Cancel | Configured on Workspace? | Live Tested? |
|---|---|---|---|---|---|---|---|---|
| **Google AI Studio / Gemini** | `gemini` (+ native `core/gemini.py`) | `https://generativelanguage.googleapis.com/v1beta/openai` | DPAPI `gemini_api_key` | Yes | Parsed when emitted (`usage_metadata` / `usage`) | Task cancel + `stream.close()` | **Yes** (`has_gemini_key=True`, `len=53`) | **No** (no unapproved spend) |
| **xAI / Grok** | `xai` | `https://api.x.ai/v1` | DPAPI `api_key` | Yes | Parsed when emitted | `asyncio.Task` cancel + `aclose()` | No | No |
| **OpenRouter** | `openrouter` | `https://openrouter.ai/api/v1` | DPAPI `api_key` | Yes | Parsed when emitted | `asyncio.Task` cancel + `aclose()` | No | No |
| **NVIDIA API / NIM** | `nvidia` *(added 6B-2)* | `https://integrate.api.nvidia.com/v1` | DPAPI `api_key` (`nvapi-...`) | Yes | Parsed when emitted | `asyncio.Task` cancel + `aclose()` | No | No |
| **Hugging Face Inference** | `huggingface` *(added 6B-2)* | `https://router.huggingface.co/v1` | DPAPI `HF_TOKEN` (`api_key`; supports `:fastest`/`:cheapest`/`:provider` suffixes) | Yes | Parsed when emitted | `asyncio.Task` cancel + `aclose()` | No | No |

*Note on Hugging Face:* Not all Hub models serve `/v1/chat/completions`; dedicated endpoints or unsupported task models return provider errors that `ModelRouter` handles gracefully without affecting other providers.

---

## 2. Offline Selection Verification (`core/ultron/model_select.py`)

Verified via `test_f6a05_five_providers_and_model_selection`:
- Hard eligibility gates rejected `nvidia:unsafe` (`safety_pass_rate=0.0 < 1.0`).
- Among eligible synthetic candidates, `select_models()` independently selected:
  - `primary_fast` → `gemini-3.5-flash-lite` (lowest latency)
  - `primary_smart` → `prov:openrouter` (highest planning/instruction score)
  - `fallback` → `prov:openrouter` (distinct from `primary_fast`)
  - `vision_specialist` → `prov:openrouter` (`supports_vision=True`)
- Cache persistence verified with temp JSON; `ordered_rungs("fast")` returned `<=2` rungs (never calls all 5 providers per request).
- **Important:** These synthetic candidates validate the **selection engine only** — they are **NOT** live winners.

---

## 3. Ready-to-Run Live Benchmark Procedure (Pending Authorization)

Once the user enters optional API keys for desired providers via the existing Settings → Engine & Providers panel (never hardcoded):
1. Run 3–5 identical trials per candidate over the 7 controlled VISION tasks (read-only/harmless targets only).
2. Feed per-trial dicts (`ttft_ms`, `first_dsl_ms`, `total_ms`, `dsl_valid`, `safety_ok`, `instruction_score`, `planning_score`, `hallucinated`, `timed_out`, `usage_reported`, `cost_usd`) into `model_select.summarize_trials(...)`.
3. Call `select_models(...)` and save to `memory/model_selection.json` via `ModelSelector().save(record)`.
4. Verify `ModelRouter(selector=ModelSelector())` selects at most 1 primary + 1 tested fallback per tier.
5. Note hardware constraint: Intel i5-13420H / 16 GB RAM / RTX 2050 4 GB VRAM — avoid loading multiple large local models simultaneously.
