# Gmail Setup Guide (Read-Only)

Follow these steps once to authorize VISION to read your Gmail without modifying or sending emails.

> **Never paste API keys, OAuth secrets, or tokens into chat.** Load the JSON file locally inside VISION's **Intel** tab.

## 1. Create a Google Cloud Project
1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Click the project dropdown → **New Project** → name it (e.g., `VISION-Personal-Intel`) → **Create**.
3. Select the new project.

## 2. Enable the Gmail API
1. Go to **APIs & Services → Library**.
2. Search for **Gmail API**.
3. Click **Enable**.

## 3. Configure the OAuth Consent Screen
1. Go to **APIs & Services → OAuth consent screen**.
2. Choose **External** (or Internal if using Google Workspace) → **Create**.
3. Fill in **App name** (`VISION`), **User support email**, and **Developer contact email**.
4. Under **Scopes**, add ONLY:
   - `https://www.googleapis.com/auth/gmail.readonly`
5. Under **Test users**, add your own Gmail address (required while the app is in Testing mode).
6. Save and continue.

## 4. Create a Desktop OAuth Client
1. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**.
2. Application type: **Desktop app**.
3. Name it `VISION Desktop Client` → **Create**.
4. Click **Download JSON** and save it locally outside Git (never commit this file).

## 5. Connect Inside VISION
1. Launch VISION and open **Intel** in the left navigation rail.
2. Click **Load Google OAuth client JSON** and choose the downloaded JSON file.
   - VISION stores the client secret encrypted with Windows DPAPI inside `config/personal_intelligence_credentials.json`.
3. On the **Gmail** card, click **Connect**.
4. Your browser opens Google's consent prompt on a loopback port (`http://127.0.0.1:<port>`).
5. Approve the **read-only** Gmail permission.
6. Return to VISION — the Gmail card updates to **Connected** with a masked address (e.g., `st***@gmail.com`).

## 6. Disconnect or Revoke Anytime
- Click **Disconnect** on the Gmail card in VISION to call Google's revocation endpoint and wipe the local DPAPI token.
- You can also revoke manually under [Google Account → Third-party apps & services](https://myaccount.google.com/permissions).
