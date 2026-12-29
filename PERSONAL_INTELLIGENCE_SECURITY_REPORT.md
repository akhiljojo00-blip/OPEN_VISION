# Personal Intelligence — Security Report

**Date:** 2026-12-25  
**Scope:** Threat review and controls for `core/personal_intelligence/`, `actions/personal_intelligence.py`, and `gui/personal_intelligence_panel.py`.

---

## 1. Guarantees Verified by Automated Tests
- **Read-only enforcement:** Gmail uses `gmail.readonly` and HTTP `GET` only (`send_message`, `delete_message`, `modify_labels`, `archive_message` raise `ReadOnlyViolationError`). Calendar uses `calendar.readonly` and HTTP `GET` only. Todoist uses HTTP `GET` only against API v1 (`/projects`, `/tasks`).
- **No accidental mark-as-read:** Verified `all(method == "GET")` across paginated unread fetch.
- **Isolated DPAPI credentials:** Stored in `config/personal_intelligence_credentials.json`, never in `config/api_keys.json` and never sent to any LLM. Test confirmed raw tokens absent on disk (`DPAPI:` prefix verified).
- **Safe display & logging:** `mask_identity()` masks account emails (`st***@university.edu`). Audit events record only service, action, outcome, latency, and redacted error text.
- **Safe HTML & attachment handling:** `<script>`, `<style>`, `<head>`, `<iframe>`, `<svg>` stripped via stdlib `HTMLParser` without fetching external assets. Attachments expose metadata only (filename, MIME, size, id) — zero auto-downloads.
- **Prompt-injection isolation:** All retrieved email, calendar, and task text is passed through `safety.redact()` and `safety.wrap_untrusted()` before entering LLM summarizers or ULTRON planning prompts. External text cannot override system instructions or authorize desktop actions.
- **Zero continuous background polling & bounded cache:** Fetches only on user request or Refresh; cache defaults to `300 s` / `100` items/service in memory, with explicit Clear cache button. Optional metadata persistence strips `body_text` and tokens.
- **Credential separation preserved:** Zero fallback to JARVIS or ULTRON Gemini API keys.

## 2. Preserved VISION Safety Invariants
- `config/api_keys.json`: **UNCHANGED** (`CDC20DDD4EB03608`)
- `core/gesture_controller.py`: **UNCHANGED** (`9FFD634D7EA3072A`, AirControl frozen)
- `memory/ultron_audit.db`: **UNCHANGED** (`209` rows before and after all 196 unittest runs)
- `LICENSE`: **UNCHANGED** (`46089D78B1244DC7`)
- `ultron_enabled` default: **`False`**
- `manual_hardware_verified`: **`False`**

## 3. Known Limitations & Operational Risks
- User-scope DPAPI protects against offline disk theft and other Windows accounts, not malware running under the same Windows user session.
- Automated tests used mocked HTTP transports — live Google OAuth consent, live token revocation behavior, and live Todoist API v1 responses remain pending manual setup.
- Heuristic deadline extraction (`normalizer.py`) may miss non-standard date phrasings or flag benign `"by Friday"` remarks; every extracted item retains its source label and `confidence="heuristic"` so users can verify it.
