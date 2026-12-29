# VISION Branding Update Report

**Date:** 2026-12-25  
**Scope:** Product B (`VISION`) in `C:\Users\akhil\Downloads\Mark-LVII-main\` and standalone `C:\Users\akhil\Downloads\VISION\`

---

## 1. Approved Identity Specification

| Element | Approved Value | Implemented Constant (`core/brand.py`) |
|---|---|---|
| Product Name | `VISION` | `PRODUCT_NAME = "VISION"` |
| Tagline | `Unified AI Desktop Assistant` | `PRODUCT_TAGLINE = "Unified AI Desktop Assistant"` |
| Startup Status | `VISION ONLINE` | `STARTUP_STATUS = "VISION ONLINE"` |
| Startup Greeting | `"At your service. For you, always ready, sir."` | `STARTUP_GREETING = "At your service. For you, always ready, sir."` |
| Developer Credit | `Developed by Akhil Jojo` | `DEVELOPER_CREDIT = "Developed by Akhil Jojo"` |
| Footer Credit | `DEVELOPED BY AKHIL JOJO` | `FOOTER_CREDIT = "DEVELOPED BY AKHIL JOJO"` |

---

## 2. Exact Files Created & Updated

| File | Exact Change |
|---|---|
| `core/brand.py` *(new)* | Centralized brand, startup status, startup greeting, developer credit, and upstream credit constants (lines 1–22). |
| `vision_main.py` *(new)* | Dedicated standalone entry point for Product B. Sets `VISION_PRODUCT_NAME=VISION`, exposes `startup_banner()`, prints `VISION ONLINE` / greeting / `Developed by Akhil Jojo`, and starts `main.main()`. |
| `memory/config_manager.py` | Lines 16–18: added optional `VISION_DATA_DIR` and `VISION_CONFIG_FILE` env overrides for independent runtime storage; default `get_assistant_name()` returns `"VISION"` (line 473). |
| `main.py` | Lines 2882–2895: emits `SYS: VISION ONLINE` (or `SYS: VISION ONLINE — sleeping...` when wake-word mode is active) and emits `VISION: At your service. For you, always ready, sir.` **once per process startup**, guarded by `self._startup_greeted` so reconnects/refreshes do not repeat it. |
| `gui/window.py` | Line 136/145: window title set to `VISION — MARK LVII` (from `_brand.PRODUCT_NAME`). Line 1281: subtitle `MARK LVII  ·  UNIFIED AI DESKTOP ASSISTANT`. Line 2335: footer uses `_brand.FOOTER_CREDIT` (`DEVELOPED BY AKHIL JOJO`). Lines 2713, 2740, 3255: fallback assistant name changed to `"VISION"`. |
| `gui/hud.py` | Line 51: default `assistant_name: str = "VISION"`. |
| `gui/overlays.py` | Line 79: `"Configure VISION before first boot."`. Line 291: `assistant_name="VISION"`. Line 1171: `"🧠  WHAT VISION REMEMBERS"`. Line 1869: `"Phone connected — VISION ready"`. |
| `gui/vision_panel.py` | Lines 315–325: footer displays `VISION — Developed by Akhil Jojo · Upstream Mark LVII by FatihMakes (CC BY-NC 4.0) · ultron_enabled=False · manual_hardware_verified=False · AirControl optional`. |
| `README.md` | Updated title, startup status/greeting, `Developed by Akhil Jojo`, Product A/B separation callout, and preserved upstream attributions + CC BY-NC 4.0 notice. |

---

## 3. Verification of Legacy Branding Scan

Scanned `main.py`, `ui.py`, `vision_main.py`, `README.md`, `core/brand.py`, `gui/window.py`, `gui/hud.py`, `gui/overlays.py`, `gui/vision_panel.py`, `gui/ultron_workspace.py`, and `gui/personal_intelligence_panel.py` for:
- `JARVIS\s+ONLINE`
- `JARVIS\s+is\s+online`
- `BY\s+FATIH`
- `Configure\s+J\.A\.R\.V\.I\.S`
- `WHAT\s+J\.A\.R\.V\.I\.S`
- `J\.A\.R\.V\.I\.S\.\s*—`

**Result:** Only **2 hits**, both intentional legal upstream attribution lines:
- `core/brand.py:18`: `"Upstream Mark LVII by FatihMakes (CC BY-NC 4.0) · "`
- `gui/vision_panel.py:318`: `"Upstream Mark LVII by FatihMakes (CC BY-NC 4.0) · "`

---

## 4. Intentional JARVIS / Historical References Preserved

The following were deliberately kept where they accurately denote operating modes, upstream lineage, internal compatibility, or the standalone product:
- Operating mode labels **`JARVIS`** and **`ULTRON`** in `NavRail`, header mode chip, and `VisionConsoleOverlay`.
- Wake-word phrase `'Hey Jarvis'` in sleeping mode prompt (`main.py:2887`).
- Internal class `JarvisUI` in `ui.py` and legacy icon filename `config/jarvis.ico`.
- Standalone Product A references (`JARVIS-Mark-LVII/`).
- Upstream `FatihMakes/Mark-LVII` attribution and `CC BY-NC 4.0` license.

---

## 5. Minor Cleanup Opportunity Noted (Not Forced)

- `VISION/README.md` Quick Start (lines 90–98) still references the existing `JARVIS-Mark-LVII.git` clone URL and `py -3.13 main.py`. Update once the user decides whether to publish a dedicated `VISION` GitHub repository and switch the Quick Start command to `py -3.13 vision_main.py`.
- `VISION/gui/window.py:3255` logs `f"SYS: Initialised. OS={os_name.upper()}. {self._assistant_name} online."` (lower-case runtime init line using configured name, defaulting to `VISION`).
