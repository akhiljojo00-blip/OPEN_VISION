# Product Separation — Next Steps & Approval Checklist

**Date:** 2026-12-25  
**Current State:** Both standalone products are built and verified locally. **No Git commits or pushes have been made.**

---

## 1. Launching Each Product Independently

### Product A — Standalone JARVIS Mark LVII (+ AirControl)
```powershell
cd C:\Users\akhil\Downloads\JARVIS-Mark-LVII
py -3.13 main.py
```

### Product B — Standalone VISION (Unified JARVIS + ULTRON + Personal Intelligence)
```powershell
cd C:\Users\akhil\Downloads\VISION
py -3.13 vision_main.py
```

Optional isolated runtime storage (useful for testing or multi-profile setups):
```powershell
$env:VISION_DATA_DIR = "C:\path\to\vision_profile"
$env:VISION_CONFIG_FILE = "C:\path\to\vision_profile\config\api_keys.json"
py -3.13 vision_main.py
```

---

## 2. Independent Configuration Setup (Recommended)

Because zero credentials or databases were copied into either standalone folder:

1. **JARVIS (`JARVIS-Mark-LVII/`):** Complete first-boot setup in its UI to create its own local `config/api_keys.json` (DPAPI-encrypted).
2. **VISION (`VISION/`):** Complete first-boot setup in its UI to create its own local `config/api_keys.json` (DPAPI-encrypted).
3. **Separate ULTRON Gemini project (optional):** In VISION Providers settings, configure `ultron_gemini_api_key` from a **separate Google Cloud project** for independent quota isolation from JARVIS Live voice.
4. **Personal Intelligence (optional, read-only):** Follow `PERSONAL_INTELLIGENCE_SETUP_CHECKLIST.md` to configure Google OAuth (`gmail.readonly`, `calendar.readonly` in `Asia/Kolkata`) and your Todoist API v1 token via DPAPI storage. Do **not** paste secrets into chat or commit them to Git.

---

## 3. Optional Future Cleanups (Pending Your Approval)

1. Update `VISION/README.md` Quick Start command from `py -3.13 main.py` to `py -3.13 vision_main.py` and update clone URL once a separate `VISION` GitHub repository is created.
2. Decide whether to leave `JARVIS-Mark-LVII/config/jarvis.ico` filename unchanged in `VISION/` or copy to a `vision.ico` asset later.
3. Wrap frozen `test_aircontrol.py` with `use_temp_config()` only if you explicitly unfreeze AirControl tests in the future (so `unittest discover` never touches `config/api_keys.json` even for `plugin_config['aircontrol']`).
4. Complete physical hardware STOP validation (`Double-Esc`, `Ctrl+Alt+G`, mouse takeover) before ever changing `manual_hardware_verified`.

---

## 4. Git / Publishing Actions Awaiting Explicit User Approval

Nothing has been committed, pushed, or published. When you review these 6 reports, let me know which option you approve:

- **Option A — Keep `JARVIS-Mark-LVII-Public` as Product A and create a new GitHub repo for Product B (`VISION`).**
- **Option B — Push updated `VISION` branding + Personal Intelligence to the existing `https://github.com/akhiljojo00-blip/JARVIS-Mark-LVII.git` repository** (while keeping `JARVIS-Mark-LVII/` standalone locally or on a separate tag/branch like `jarvis-standalone`).
- **Option C — Keep both folders local for now** while you finish live Personal Intelligence OAuth setup and physical hardware validation.
