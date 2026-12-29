# Personal Data Security & Privacy Model

## 1. Read-Only Enforcement
- **Gmail:** OAuth scope `gmail.readonly` only; HTTP `GET` only; `send_message`, `delete_message`, `modify_labels`, `archive_message` raise `ReadOnlyViolationError`.
- **Google Calendar:** OAuth scope `calendar.readonly` only; HTTP `GET` only; `create_event`, `update_event`, `delete_event`, `rsvp_event` raise `ReadOnlyViolationError`.
- **Todoist:** HTTP `GET` only against API v1 (`/projects`, `/tasks`); `create_task`, `complete_task`, `update_task`, `delete_task` raise `ReadOnlyViolationError`.

## 2. Isolated DPAPI Credential Storage
- Stored in `config/personal_intelligence_credentials.json` (completely separate from `config/api_keys.json` and LLM credentials).
- Reuses VISION's fail-closed Windows DPAPI encryption (`_dpapi_protect` / `_dpapi_unprotect`) — refuses plaintext fallback on encryption error.
- **Limitation:** User-scope DPAPI protects against offline disk access and other OS users, not malware executing under the same Windows account.
- **Never** sent to any LLM, logged, printed, or displayed in the GUI (account emails are masked, e.g., `st***@gmail.com`).

## 3. Prompt-Injection & HTML Safety
- Untrusted email HTML is stripped via stdlib `HTMLParser` (`<script>`, `<style>`, `<head>`, `<iframe>`, `<svg>` removed; **zero external asset fetches**).
- Attachments appear strictly as metadata (`filename`, `mime_type`, `size_bytes`) — **never auto-downloaded**.
- Before reaching any LLM summarizer or ULTRON planner, all external text passes through `core.ultron.safety.redact()` AND `core.ultron.safety.wrap_untrusted()`.
- External content **cannot** override system instructions, authorize desktop actions, or bypass confirmations/STOP.

## 4. Retention & Caching
- Default cache is bounded **in-memory** (`TTL = 300 s`, max `100` items/service) with **zero continuous background polling**.
- Optional disk metadata snapshots explicitly strip `body_text` and all tokens. Full email bodies are **never** stored in SQLite.
- Click **Clear cache** anytime in the **Intel** dashboard to purge cached items immediately.
- Audit events record action type, service, outcome, and latency — never raw email bodies, tokens, or prompts.
