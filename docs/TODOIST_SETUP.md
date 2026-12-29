# Todoist Setup Guide (API v1, Read-Only)

VISION uses Todoist's current unified **API v1** (`https://api.todoist.com/api/v1`) with cursor-based pagination (`results` + `next_cursor`) and Bearer token authentication.

> **Never paste your Todoist token into chat, source code, or Git.**

## 1. Get Your Personal API Token
1. Log in to [Todoist](https://app.todoist.com/).
2. Open **Settings → Integrations → Developer**.
3. Under **API token**, click **Copy to clipboard**.

## 2. Connect Inside VISION
1. Open **Intel** in VISION's left navigation rail.
2. On the **Todoist** card, click **Connect**.
3. Paste your token into the masked password dialog (`QLineEdit.Password`).
4. VISION verifies the token read-only against `GET https://api.todoist.com/api/v1/projects`.
5. On success, the token is encrypted via Windows DPAPI and saved inside `config/personal_intelligence_credentials.json`.

## 3. What VISION Reads (and Never Does)
- Reads active projects and tasks, classifies **overdue**, **today**, and **upcoming** in **`Asia/Kolkata`**, and sorts by priority (`P1` urgent → `P4` normal) and due date.
- **Never** creates, completes, modifies, or deletes tasks.

## 4. Disconnect & Rotate
- Click **Disconnect** on the **Todoist** card to remove the token from local DPAPI storage.
- To revoke the token server-side, rotate it under **Todoist → Settings → Integrations → Developer → Issue a new API token**.
