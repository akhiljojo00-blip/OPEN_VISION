# Personal Intelligence — User Guide

VISION includes a strictly **read-only** Personal Intelligence module uniting:

- **Gmail** (`gmail.readonly`) — unread & important emails, sender/subject/date/keyword/label search, conversation threads, safe HTML stripping, attachment metadata only (zero auto-downloads), university/project/work categorization, and deadline/action extraction.
- **Google Calendar** (`calendar.readonly`) — today, tomorrow, weekly, and upcoming schedules converted to **Asia/Kolkata**, event search, attendees/locations/descriptions, and overlap detection.
- **Todoist** (API v1 `https://api.todoist.com/api/v1`) — projects, active/overdue/today/upcoming tasks, cursor-based pagination, priority sorting (`P1`–`P4`).

## Architecture Highlights
- Package: `core/personal_intelligence/`
- Action tool (shared by JARVIS & ULTRON): `actions/personal_intelligence.py`
- Native PyQt6 Dashboard: `NavRail → Intel` (`gui/personal_intelligence_panel.py`)
- Credential store: isolated DPAPI-encrypted `config/personal_intelligence_credentials.json` (never mixed with `config/api_keys.json` or LLM keys)
- **No automatic continuous polling.** Data is fetched only when you ask or click **Refresh**.
- **No write operations.** VISION never sends, archives, deletes, or marks emails read; never creates/edits/cancels events; never creates/completes/deletes tasks.

## Example JARVIS Commands
- `"Summarize my unread emails."`
- `"Check my latest emails."`
- `"Do I have any important university emails?"`
- `"What is my schedule today?"`
- `"What meetings do I have tomorrow?"`
- `"Show my overdue tasks."`
- `"What should I finish today?"`
- `"Find assignment deadlines in my emails."`
- `"Give me my daily briefing."`

## Status Definitions
- **Implemented:** Full code in `core/personal_intelligence/`, `actions/personal_intelligence.py`, `gui/personal_intelligence_panel.py`.
- **Automated-test / Mock-tested:** Verified offline with `httpx.MockTransport` and temp DPAPI stores (`tests/test_personal_intelligence.py`).
- **Live-account authenticated / Live API tested:** **Not yet completed** — requires your manual Google OAuth consent and Todoist token setup. See:
  - [GMAIL_SETUP.md](GMAIL_SETUP.md)
  - [GOOGLE_CALENDAR_SETUP.md](GOOGLE_CALENDAR_SETUP.md)
  - [TODOIST_SETUP.md](TODOIST_SETUP.md)
  - [PERSONAL_DATA_SECURITY.md](PERSONAL_DATA_SECURITY.md)
