# Personal Intelligence — Manual Setup Checklist

Follow these steps to connect your real accounts (no secrets should ever be pasted into chat).

## Gmail + Google Calendar (Read-Only OAuth 2.0)
- [ ] Open [Google Cloud Console](https://console.cloud.google.com/) and create a project (e.g., `VISION-Personal-Intel`).
- [ ] Enable **Gmail API** (`APIs & Services → Library`).
- [ ] Enable **Google Calendar API** (`APIs & Services → Library`).
- [ ] Configure **OAuth consent screen** (`External`), add your email under **Test users**, and add ONLY these read-only scopes:
  - `https://www.googleapis.com/auth/gmail.readonly`
  - `https://www.googleapis.com/auth/calendar.readonly`
- [ ] Create an **OAuth client ID** of type **Desktop app** and download the JSON file locally (do not commit it to Git).
- [ ] Launch VISION → open **Intel** in the left navigation rail.
- [ ] Click **Load Google OAuth client JSON** and select the downloaded JSON file.
- [ ] Click **Connect** on the **Gmail** card and approve read-only access in your browser.
- [ ] Click **Connect** on the **Google Calendar** card and approve read-only access in your browser.

## Todoist (API v1, Read-Only)
- [ ] Open [Todoist](https://app.todoist.com/) → **Settings → Integrations → Developer**.
- [ ] Copy your **API token**.
- [ ] In VISION → **Intel**, click **Connect** on the **Todoist** card and paste your token into the masked password box.

## Smoke Verification (Once Connected)
- [ ] Click **Refresh** in **Intel** and confirm real unread emails, today's `Asia/Kolkata` events, and Todoist tasks populate.
- [ ] Ask JARVIS: `"Give me my daily briefing."` and `"What is my schedule today?"`.
- [ ] Verify unread Gmail messages remain **unread** after VISION reads them.
- [ ] Click **Clear cache** and confirm cache purges cleanly.
- [ ] Test **Disconnect** on one service to confirm the other two remain connected.
- [ ] *(Optional)* Approve Git commit & push once satisfied.
