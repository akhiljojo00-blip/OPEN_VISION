# Gmail Email Analysis Test Report

**Date:** 2026-12-25  
**Python:** `py -3.13` (Python `3.13.17`)  
**Platform:** Windows 11 Home, `QT_QPA_PLATFORM=offscreen`  
**Privacy Guarantee:** Zero real email subjects, senders, bodies, OAuth tokens, or API keys appear in this report.

---

## 1. Per-Stage Verification Status

| Stage | Status | Evidence |
|---|---|---|
| **A. Gmail retrieval (live read-only)** | **PASS** | `VISION/`: `connected=True`, `read_only=True`, `RETRIEVAL_OK: count=15`, `elapsed_ms=9321.5`, strictly `GET` |
| **B. Normalization (live + synthetic)** | **PASS** | Live `15/15` have `sender`, `subject`, `timestamp_iso`, `snippet`, `body_text`; `unread=15`, `important=1` (unread) / `2` (recent), `university=4`. Synthetic null/empty/10k-char bodies handled safely with secret redaction. |
| **C. Deterministic summarization (live 6/6)** | **PASS** | All 6 queries returned `status=done`, `source=deterministic`, `llm_status=not_requested`, `has_untrusted_wrap=True` (see Table 2). |
| **D. Gemini summarization (live)** | **PASS** | `LLM_Q1` (`source=llm`, `llm_status=ok`, `1228` chars, `12779 ms`) and `LLM_Q2` (`source=llm`, `llm_status=ok`, `15817 ms`, `1268` chars) succeeded live against configured Gemini key after falling through a `LIVE` rung `TimeoutError` to REST. |
| **E. JARVIS tool dispatch & Intel panel** | **PASS** *(tool + Qt UI verified; spoken mic→speaker round-trip not run here)* | `actions.personal_intelligence.run_personal_query()` returned valid `status=done` on all 6 live queries and 6 synthetic queries; `HUD_SHOW_COUNT=8`; headless Qt `PersonalIntelligencePanel` smoke test passed (`QT_PI_SUMMARIZE_OK: Summary (deterministic: not_requested)`, exit `0`). |
| **F. Failure handling when Gemini unavailable** | **PASS (unit-tested)** | Verified distinct non-secret fallback status codes: `quota_exhausted`, `timeout`, `auth_error`, `signature_error:TypeError`, `empty_response`, and `privacy_disabled`. Each returned a useful deterministic summary with explicit status note. |
| **G. Privacy & read-only regression tests** | **PASS** | `78 / 78` passed in `4.634s` (`tests.test_personal_intelligence`, `tests.test_credential_isolation_and_budget`, `tests.test_security`, exit `0`). Confirmed all HTTP methods `GET`, `<<<UNTRUSTED>>>` wrapping for model, unwrapped text for HUD, secret redaction, DPAPI fail-closed behavior. |

---

## 2. Safe Live Read-Only 6-Query Results (`VISION/`)

```text
CONFIG_ULTRON_ENABLED: False
HAS_GEMINI_KEY: True

DET_Q1 (8966ms): {'status': 'done', 'service': 'gmail', 'source': 'deterministic', 'count': '15', 'llm_status': 'not_requested', 'has_untrusted_wrap': True, 'total_len': 2564}
DET_Q2 (8843ms): {'status': 'done', 'service': 'gmail', 'source': 'deterministic', 'count': '15', 'llm_status': 'not_requested', 'has_untrusted_wrap': True, 'total_len': 2549}
DET_Q3 (0ms):    {'status': 'done', 'service': 'gmail', 'source': 'deterministic', 'count': '2',  'llm_status': 'not_requested', 'has_untrusted_wrap': True, 'total_len': 884}
DET_Q4 (8445ms): {'status': 'done', 'service': 'gmail', 'source': 'deterministic', 'count': '15', 'llm_status': 'not_requested', 'has_untrusted_wrap': True, 'total_len': 2650}
DET_Q5 (8575ms): {'status': 'done', 'service': 'gmail', 'source': 'deterministic', 'count': '15', 'llm_status': 'not_requested', 'has_untrusted_wrap': True, 'total_len': 2724}
DET_Q6 (1ms):    {'status': 'done', 'service': 'gmail', 'source': 'deterministic', 'count': '10', 'llm_status': 'not_requested', 'has_untrusted_wrap': True, 'total_len': 2598}

[Gemini] live: TimeoutError:
LLM_Q1 (12779ms): {'status': 'done', 'service': 'gmail', 'source': 'llm', 'count': '15', 'llm_status': 'ok', 'has_untrusted_wrap': True, 'total_len': 1228}
[Gemini] live: TimeoutError:
LLM_Q2 (15817ms): {'status': 'done', 'service': 'gmail', 'source': 'llm', 'count': '15', 'llm_status': 'ok', 'has_untrusted_wrap': True, 'total_len': 1268}
HUD_SHOW_COUNT: 8 LAST_LEN: 1105
LIVE_CHECK_EXIT=0
```

Query mapping:
- `Q1`: `"Summarize my latest emails."`
- `Q2`: `"Summarize my unread emails."`
- `Q3`: `"Find important emails."` (cache hit: `0 ms`)
- `Q4`: `"Show my university emails."`
- `Q5`: `"Find emails containing internship opportunities."`
- `Q6`: `"What are the important things I need to respond to?"` (cache hit: `1 ms`)

---

## 3. Commands Executed & Exit Codes

1. `py -3.13 -m unittest tests.test_personal_intelligence tests.test_credential_isolation_and_budget tests.test_security` → **`Ran 78 tests in 4.634s — OK` (`UNIT_EXIT=0`)**
2. Headless Qt smoke test (`PersonalIntelligencePanel.summarize_emails_async()`) → **`QT_PI_SUMMARIZE_OK` (`QT_SMOKE_EXIT=0`)**
3. Safe live read-only 6-query + 2-LLM check inside `C:\Users\akhil\Downloads\VISION\` → **`LIVE_CHECK_EXIT=0`**

---

## 4. Remaining Limitations (Honestly Noted)

1. **Live voice microphone-to-speaker test:** Verified up through `actions.personal_intelligence.run_personal_query()` and live Gemini REST summarization, not an audible live mic/speaker utterance session.
2. **Gemini `LIVE` rung timeout latency:** On both live LLM calls, the `LIVE` one-shot rung timed out (`TimeoutError`) before `core/gemini.py` fell back to REST (`12.8 s`–`15.8 s` total). `gemini.py` handled the fallback automatically and returned valid LLM summaries (`llm_status=ok`). Consider placing REST before `LIVE` for email summarization in a future optimization if lower latency is desired.
3. **Uncached Gmail search latency:** Fetching 15 individual `format=full` messages sequentially over HTTP GET takes ~`8.4–9.3 s` when uncached (cached hits like `Q3`/`Q6` take `0–1 ms`).
4. **Live `personal_intelligence_credentials.json`:** Present only in `VISION/config/` (not touched or copied); `Mark-LVII-main` does not have live Gmail OAuth credentials configured.
5. **Non-blocking warning:** `FutureWarning: The pynvml package is deprecated` from `gui/metrics.py:158`.
