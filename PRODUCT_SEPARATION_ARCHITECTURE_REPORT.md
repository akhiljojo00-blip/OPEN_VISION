# Product Separation Architecture Report

**Date:** 2026-12-25  
**Workspace:** `C:\Users\akhil\Downloads\Mark-LVII-main`  
**Status:** Separation complete locally — **no Git commits or pushes performed** (awaiting explicit user approval).

---

## 1. Executive Summary

The codebase has been cleanly separated into **two independent products** with distinct directories, application identities, entry points, and isolated runtime configuration/data paths — without deleting the original repository, modifying `JARVIS-Mark-LVII-Public`, copying secrets or databases, or altering upstream licenses.

| Attribute | Product A — Standalone JARVIS | Product B — VISION |
|---|---|---|
| Directory | `C:\Users\akhil\Downloads\JARVIS-Mark-LVII\` | `C:\Users\akhil\Downloads\VISION\` |
| Source origin | Recovered from verified Git commit `94d0974` (`Initial public release: JARVIS Mark LVII with AirControl`) in `JARVIS-Mark-LVII-Public` | Clean standalone copy of the unified codebase from `Mark-LVII-main` (excluding all secrets, DBs, caches, and backups) |
| Source files (excl. `__pycache__`) | `129` tracked files at `94d0974` (`151` total on disk after smoke-test bytecode) | `251` clean source files (`375` total on disk after test bytecode) |
| Entry point | `py -3.13 main.py` | `py -3.13 vision_main.py` (also supports `main.py`) |
| Window title | `'JARVIS — MARK LVII'` | `'VISION — MARK LVII'` |
| Startup status | `SYS: JARVIS online.` / sleeping variant | `SYS: VISION ONLINE` |
| Startup greeting | Original JARVIS behavior | `"At your service. For you, always ready, sir."` (emitted once per startup via `_startup_greeted`) |
| Developer credit | Upstream Mark LVII by `FatihMakes` | `Developed by Akhil Jojo` (upstream `FatihMakes` / `CC BY-NC 4.0` preserved) |
| AirControl (`core/gesture_controller.py`) | **Included & preserved** | **Optional / frozen** (not a mandatory dependency; never imported by `core/ultron/`) |
| ULTRON (`core/ultron/`) | **Absent** | **Included** (`ultron_enabled=False` default, `manual_hardware_verified=False`) |
| Personal Intelligence (`core/personal_intelligence/`) | **Absent** | **Included** (read-only Gmail, Google Calendar `Asia/Kolkata`, Todoist API v1) |
| News Intelligence | Upstream topic monitoring/news action | Integrated via `actions/web_search.py` (`_news`), `main.py` morning briefing phase 2, and `core/routines` (not a standalone microservice) |
| Config & data files copied | **None** (`api_keys.json` & `ultron_audit.db` absent) | **None** (`api_keys.json`, `.bak`, `.db`, `.env`, `personal_intelligence_credentials.json` all excluded) |
| `LICENSE` SHA256 prefix | `46089D78B1244DC7` | `46089D78B1244DC7` |

---

## 2. Project Separation Map

### Existing Repositories / Directories

| Path | Role | Mutated? |
|---|---|---|
| `C:\Users\akhil\Downloads\Mark-LVII-main\` | Original development workspace (no `.git`; holds live `config/api_keys.json` and `memory/ultron_audit.db` with `209` rows) | Branding, `core/brand.py`, `vision_main.py`, and `VISION_*` env overrides applied; live credentials & audit DB **untouched**. |
| `C:\Users\akhil\Downloads\JARVIS-Mark-LVII-Public\` | Public Git repo (`origin`: `https://github.com/akhiljojo00-blip/JARVIS-Mark-LVII.git`, `HEAD`: `a9955cf`) | **Untouched** (read-only `git archive 94d0974` source; working tree clean). |
| `C:\Users\akhil\Downloads\JARVIS-Mark-LVII\` | **New Product A** — Standalone JARVIS Mark LVII + AirControl | Created fresh from `94d0974`. |
| `C:\Users\akhil\Downloads\VISION\` | **New Product B** — Standalone unified VISION | Created fresh with secrets/DBs/backups stripped. |

### Recoverable Backup

Before modifying branding or configuration files in `Mark-LVII-main`, original copies were saved to:
- `C:\Users\akhil\.gemini\antigravity\brain\437635cf-6381-4b33-a7a4-ac3019b9aa3f\scratch\pre_separation_backup\`
  - `main.py`
  - `README.md`
  - `gui/hud.py`
  - `gui/overlays.py`
  - `gui/vision_panel.py`
  - `gui/window.py`
  - `memory/config_manager.py`

---

## 3. What Was Separated vs. Intentionally Shared

### Separated Independently
- **Directory roots & entry points:** `JARVIS-Mark-LVII/main.py` vs `VISION/vision_main.py`.
- **Product identity:** `VISION` brand constants centralized in `core/brand.py`; standalone JARVIS retains original `JARVIS` identity.
- **Capabilities:** `core/ultron/`, `core/personal_intelligence/`, `gui/ultron_workspace.py`, `gui/vision_panel.py`, and `gui/personal_intelligence_panel.py` exist **only** in Product B (`VISION/`).
- **Runtime config & data paths:** `VISION/memory/config_manager.py` (lines 16–18) supports:
  - `VISION_DATA_DIR` → redirects `CONFIG_DIR` to `<VISION_DATA_DIR>/config`
  - `VISION_CONFIG_FILE` → redirects `CONFIG_FILE` to an explicit path (`BACKUP_FILE` derives as `<name>.bak`)
  - When unset, each product resolves `BASE_DIR / "config" / "api_keys.json"` inside its **own** directory, so `JARVIS-Mark-LVII/` and `VISION/` never share config or database files.
- **Mode-level credential isolation (inside VISION):** JARVIS voice (`gemini_api_key`) and ULTRON planning (`ultron_gemini_api_key`) remain strictly isolated with no silent fallback.

### Intentionally Shared (Lineage / Host Environment)
- **Upstream Mark LVII core architecture & license (`CC BY-NC 4.0`):** Both products descend from `FatihMakes/Mark-LVII` and preserve identical `LICENSE` files (`SHA256: 46089D78B1244DC7`).
- **Host Python runtime:** Both run on `py -3.13` (Python `3.13.17`) on Windows 11.
- **Legacy UI helper naming (internal API compatibility):** Internal class name `JarvisUI` in `ui.py` and icon filename `config/jarvis.ico` remain in `VISION/` to avoid unnecessary breaking refactors.

---

## 4. Safety & Non-Negotiable Constraints Preserved

- `ultron_enabled = False` by default in `VISION`.
- `manual_hardware_verified = False` by default in `core/ultron/loop.py` (line 223).
- Unrestricted autonomy remains disabled.
- AirControl (`core/gesture_controller.py`, hash `9FFD634D7EA3072A` in `Mark-LVII-main`) was **not modified** and is **not imported** by `core/ultron/`.
- Production `config/api_keys.json` (`CDC20DDD4EB03608`) and `memory/ultron_audit.db` (`209` rows) in `Mark-LVII-main` were **not copied or modified**.
- **No Git commits, pushes, branch deletions, or history rewrites were performed.**
