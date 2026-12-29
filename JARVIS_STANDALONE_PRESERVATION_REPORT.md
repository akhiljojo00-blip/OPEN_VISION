# JARVIS Standalone Preservation Report

**Date:** 2026-12-25  
**Product A Directory:** `C:\Users\akhil\Downloads\JARVIS-Mark-LVII\`  
**Source Commit:** `94d0974` (`Initial public release: JARVIS Mark LVII with AirControl`) in `C:\Users\akhil\Downloads\JARVIS-Mark-LVII-Public`

---

## 1. Recovery Method

Instead of duplicating the integrated VISION codebase and stripping files out, **Product A was recovered cleanly from verified historical Git history**:

- Exported via `git archive 94d0974` from `C:\Users\akhil\Downloads\JARVIS-Mark-LVII-Public` into `C:\Users\akhil\Downloads\JARVIS-Mark-LVII\`.
- Zero files from `VISION/`, `core/ultron/`, or `core/personal_intelligence/` were mixed in.
- `JARVIS-Mark-LVII-Public` was not modified (clean working tree; HEAD remains at `a9955cf`).

---

## 2. Preservation Verification

| Check | Result | Evidence |
|---|---|---|
| Standalone directory created | **PASS** | `C:\Users\akhil\Downloads\JARVIS-Mark-LVII\` (`129` source files from `94d0974`; `151` files on disk after smoke-test `__pycache__`) |
| AirControl present & intact | **PASS** | `core/gesture_controller.py` exists (`AIRCONTROL_EXISTS: True`) |
| Upstream license preserved | **PASS** | `LICENSE` SHA256 prefix `46089D78B1244DC7` (matches `Mark-LVII-main` and `VISION`) |
| No ULTRON leakage | **PASS** | `core/ultron/` absent (`NO_ULTRON: True`) |
| No Personal Intelligence leakage | **PASS** | `core/personal_intelligence/` absent (`NO_PI: True`) |
| No credentials copied | **PASS** | `config/api_keys.json` absent (`JARVIS_HAS_APIKEYS=False`) |
| No audit DB copied | **PASS** | `memory/ultron_audit.db` absent (`JARVIS_HAS_AUDITDB=False`) |
| Original JARVIS identity intact | **PASS** | `gui/window.py:128` defaults to `"JARVIS"`; `main.py:2842,2846` emit `"SYS: JARVIS online..."` |
| Launches without VISION | **PASS** | Offscreen Qt smoke test exited `0` with `JARVIS_WINDOW_TITLE: 'JARVIS — MARK LVII'` |

---

## 3. Standalone Smoke Test Output

Command run inside `C:\Users\akhil\Downloads\JARVIS-Mark-LVII\` with `QT_QPA_PLATFORM=offscreen`:

```text
JARVIS_WINDOW_TITLE: 'JARVIS — MARK LVII'
AIRCONTROL_EXISTS: True
NO_ULTRON: True
NO_PI: True
JARVIS_SMOKE_EXIT=0
```

---

## 4. Original Files Left Untouched

- `C:\Users\akhil\Downloads\Mark-LVII-main\core\gesture_controller.py`: SHA256 prefix `9FFD634D7EA3072A` (unchanged).
- `C:\Users\akhil\Downloads\Mark-LVII-main\config\api_keys.json`: SHA256 prefix `CDC20DDD4EB03608` (unchanged).
- `C:\Users\akhil\Downloads\Mark-LVII-main\LICENSE`: SHA256 prefix `46089D78B1244DC7` (unchanged).
- `C:\Users\akhil\Downloads\Mark-LVII-main\memory\ultron_audit.db`: `209` rows in `audit_events` (unchanged).

---

## 5. Known Notes

- Product A does not include its own `.git` directory yet (it is a clean standalone working directory exported from `94d0974`). It remains completely independent from `JARVIS-Mark-LVII-Public` and `VISION/`.
- No API key is bundled. To run live voice mode inside `JARVIS-Mark-LVII/`, the user configures a key on first boot via the setup screen.
- Non-blocking upstream warning observed on import: `FutureWarning: The pynvml package is deprecated` from `gui/metrics.py:158`.
