# Google Calendar Setup Guide (Read-Only)

> **Timezone:** VISION converts all calendar timestamps to **`Asia/Kolkata`** by default.

## 1. Enable the Google Calendar API
1. Open the same Google Cloud project you created in [GMAIL_SETUP.md](GMAIL_SETUP.md).
2. Go to **APIs & Services → Library**.
3. Search for **Google Calendar API** → click **Enable**.

## 2. Add the Read-Only Scope
1. Go to **APIs & Services → OAuth consent screen → Scopes**.
2. Add ONLY:
   - `https://www.googleapis.com/auth/calendar.readonly`
3. Confirm your Google email is listed under **Test users**.

## 3. Connect Inside VISION
1. If you already loaded your Desktop OAuth client JSON for Gmail, you do **not** need to load it again.
2. Open **Intel** in VISION's left navigation rail.
3. On the **Google Calendar** card, click **Connect**.
4. Approve the read-only Calendar permission in your browser.
5. VISION stores the token independently from Gmail (encrypted with Windows DPAPI).

## 4. What VISION Reads (and Never Does)
- Reads upcoming, today's, tomorrow's, and weekly events, locations, descriptions (sanitized), and attendees when permitted.
- Detects overlapping timed events deterministically.
- **Never** creates, updates, cancels, deletes, or RSVPs to events.

## 5. Disconnect & Revoke
- Click **Disconnect** on the **Google Calendar** card to revoke the token and wipe local credentials (Gmail and Todoist stay unaffected).
