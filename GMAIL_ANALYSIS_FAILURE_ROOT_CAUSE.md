# Gmail Email Analysis Failure — Root Cause Analysis

**Date:** 2026-12-25  
**Affected Products:** `C:\Users\akhil\Downloads\VISION\` (active Gmail OAuth) and `C:\Users\akhil\Downloads\Mark-LVII-main\`  
**Severity:** High (100% failure rate on every JARVIS/VISION voice/text email analysis request; 100% silent failure rate on LLM email/briefing summarization)

---

## 1. Executive Summary

Gmail OAuth, retrieval, and normalization were **not broken**. Live read-only diagnostic verification in `VISION/` confirmed:
- `GMAIL_STATUS: connected=True, read_only=True`
- `RETRIEVAL_OK: count=15, elapsed_ms=9321.5`
- `FIELD_STATS: has_sender=15, has_subject=15, has_ts=15, has_snippet=15, has_body=15, unread=15, important=1, university=4`
- `DET_SUMMARY_OK: len=1105, lines=9`

The failure occurred downstream in **two exact code defects** plus **routing/error-handling gaps**:

---

## 2. Root Cause #1 (Primary — Caused Generic "Technical Code Conflict" Response)

- **File:** `actions/personal_intelligence.py`, line 54 (before fix)
- **Buggy code:**
  ```python
  return outcome.done("personal_intelligence", text[:1800])
  ```
- **Exact contract (`core/outcome.py:94`):**
  ```python
  def done(action: str, /, **facts: Any) -> str:
  ```
- **Exception raised on EVERY call (6/6 queries reproduced):**
  ```text
  TypeError: done() takes 1 positional argument but 2 were given
  ```
- **Why the user heard a generic "technical code conflict" message:**  
  `actions/personal_intelligence.py` caught the `TypeError` on lines 55–56 and returned:
  ```text
  status=failed action=personal_intelligence reason="TypeError: done() takes 1 positional argument but 2 were given" -- This did NOT happen. Tell the user so in their own language, with the reason. Do not claim any part of it succeeded.
  ```
  Gemini Live then paraphrased that `TypeError` to the user as a technical code conflict — even though Gmail had already retrieved and normalized all 15 emails cleanly.

- **Why existing tests missed it:**  
  `tests/test_personal_intelligence.py` tested `GmailAdapter`, `PersonalIntelligenceManager`, and `summarizer.summarize_emails()`, but never called `actions.personal_intelligence.run_personal_query()`.

---

## 3. Root Cause #2 (Secondary — Silently Disabled 100% of LLM Summarization)

- **Files:**
  - `core/gemini.py`, line 926 (`def text(...)`)
  - `core/personal_intelligence/summarizer.py`, line 97 (`_default_llm_text`)
  - `core/personal_intelligence/briefing.py`, line 159 (`build_daily_briefing`)
- **Buggy signature (`core/gemini.py`):**
  ```python
  def text(contents, tier: str = FAST, config=None,
           timeout_ms: int = DEFAULT_TIMEOUT_MS, key: str = "", default: str = "") -> str:
  ```
  Even though `gemini.call()` **already** accepted `mode: str = "jarvis"`, `gemini.text()` omitted `mode`.
- **Exception raised when live LLM summarization ran:**
  ```text
  TypeError: text() got an unexpected keyword argument 'mode'
  ```
- **Why it stayed hidden:**  
  Both `summarizer.py:146` and `briefing.py:162` used bare `except Exception: pass`, silently swallowing the `TypeError` and dropping back to metadata-only output without logging any error code.

---

## 4. Tertiary Functional & Security Gaps Identified

1. **Query routing gaps (`core/personal_intelligence/manager.py`):**
   - `"Summarize my latest emails."` fetched only unread (`get_unread_emails()`), missing read recent emails.
   - `"Find important emails."` dumped all unread emails instead of filtering `is_important`.
   - `"Show my university emails."` searched a narrow 4-word query (`assignment OR exam OR deadline OR university`), missing `college`, `course`, `semester`, `lecture`, `professor`, `submission`, `lab`, `quiz`.
   - `"Find emails containing internship opportunities."` fell into generic unread emails instead of searching career/internship terms or categorizing `opportunities`.
   - `"What are the important things I need to respond to?"` fell through to `format_briefing_text(get_daily_briefing())` instead of identifying reply/action emails.
2. **Summarization defaults & context (`actions/personal_intelligence.py`, `summarizer.py`):**
   - `TOOL` defaulted `summarize` to `False`, so natural-language requests like *"Summarize my latest emails"* never asked for semantic prose summarization unless the model explicitly passed `summarize=true`.
   - `summarize_emails()` omitted extracted `action_items`, `extracted_deadlines`, and `categories` from the bounded prompt context.
   - Errors were never differentiated (quota vs timeout vs auth vs signature error vs empty output).
3. **Model-facing prompt-injection wrapping:**
   - Once Root Cause #1 is fixed, returning raw email-derived prose directly to Gemini Live without `outcome.untrusted(...)` would omit the untrusted-data boundary on the voice-model channel.
4. **Intel panel UX gap (`gui/personal_intelligence_panel.py`):**
   - The panel only exposed `Refresh` (`use_llm=False`) with no dedicated action to trigger bounded email summarization directly inside the panel.

---

## 5. Reproduction Output (Before Fix, Synthetic Mock)

```text
DEFAULT_LLM_TEXT_EXC: TypeError "text() got an unexpected keyword argument 'mode'"
Q1 (tool): status=failed action=personal_intelligence reason="TypeError: done() takes 1 positional argument but 2 were given"
Q2 (tool): status=failed action=personal_intelligence reason="TypeError: done() takes 1 positional argument but 2 were given"
Q3 (tool): status=failed action=personal_intelligence reason="TypeError: done() takes 1 positional argument but 2 were given"
Q4 (tool): status=failed action=personal_intelligence reason="TypeError: done() takes 1 positional argument but 2 were given"
Q5 (tool): status=failed action=personal_intelligence reason="TypeError: done() takes 1 positional argument but 2 were given"
Q6 (tool): status=failed action=personal_intelligence reason="TypeError: done() takes 1 positional argument but 2 were given"
```
