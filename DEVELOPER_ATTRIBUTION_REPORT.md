# Developer Attribution & Licensing Report

**Date:** 2026-12-25  
**Scope:** Product A (`JARVIS-Mark-LVII/`) and Product B (`VISION/`)

---

## 1. Developer Credit Applied to VISION

Akhil Jojo is credited for the **VISION integration, dual-mode architecture, ULTRON engine, credential isolation, Personal Intelligence module, branding, and original modifications**:

| Location | Exact Display Text |
|---|---|
| `core/brand.py:14` | `DEVELOPER_CREDIT = "Developed by Akhil Jojo"` |
| `core/brand.py:15` | `FOOTER_CREDIT = "DEVELOPED BY AKHIL JOJO"` |
| `core/brand.py:22` | `ABOUT_LINE = "VISION — Developed by Akhil Jojo · Upstream Mark LVII by FatihMakes (CC BY-NC 4.0) · ..."` |
| `vision_main.py:25` | Startup banner prints `Developed by Akhil Jojo` |
| `gui/window.py:2335` | Main window footer: `F4 MUTE   ·   F11 FULLSCREEN   ·   ESC INTERRUPT   ·   DEVELOPED BY AKHIL JOJO` |
| `gui/vision_panel.py:317` | `VISION — Developed by Akhil Jojo · Upstream Mark LVII by FatihMakes (CC BY-NC 4.0) · ...` |
| `README.md:3,189` | `**Developed by Akhil Jojo**` (with explicit note that authorship applies only to VISION integration and original modifications) |

---

## 2. Preserved Upstream Attributions & Licenses

No upstream copyright, author credit, or license file was removed or replaced.

| Upstream Project | Author / Origin | License | Preservation Status |
|---|---|---|---|
| **Mark LVII** | `FatihMakes` (`github.com/FatihMakes/Mark-LVII`) | **CC BY-NC 4.0** (Non-Commercial) | Full `LICENSE` preserved identically in `Mark-LVII-main`, `JARVIS-Mark-LVII`, and `VISION` (`SHA256: 46089D78B1244DC7`). Explicit credit kept in `core/brand.py`, `gui/vision_panel.py`, and `README.md`. |
| **OpenUltron** | `codeWithNitish01` (`github.com/codeWithNitish01/OpenUltron`) | **Apache License 2.0** | Clean-room architectural inspiration only (fastpaths, typed streaming DSL, routing, dual-mode UI concepts); zero source files copied. Credited in `core/brand.py` and `README.md`. |
| **Nūs Companion** | `potlakai` (`github.com/potlakai/nus-companion`) | **Apache License 2.0** | Clean-room architectural inspiration only (snapshot/OCR coordination, consent gating, protected-field refusal). Credited in `core/brand.py` and `README.md`. |
| **OpenAI Skydive** | OpenAI (`openai.com/index/meet-skydive/`) | Conceptual reference | Conceptual inspiration for streaming dispatch and interruption (not continuous live video parity). Credited in `core/brand.py` and `README.md`. |

---

## 3. Commercial-Use & Authorship Notice

- Because both **JARVIS Mark LVII** and **VISION** derive from Mark LVII under **CC BY-NC 4.0**, **neither product carries unrestricted commercial-use rights**.
- Akhil Jojo claims authorship **only** for original VISION integration code and modifications — **never** for third-party libraries or upstream Mark LVII source code.
- In standalone Product A (`JARVIS-Mark-LVII/`), the original upstream `FatihMakes` attribution and code remain completely untouched.

---

## 4. Runtime Attribution Verification

In the offscreen Qt smoke test of `VISION/gui/vision_panel.py`:
- `AKHIL_IN_CONSOLE: True`
- `FATIH_PRESERVED: True`
- `CC_BY_NC_PRESERVED: True`
- `VISION_FOOTER: 'DEVELOPED BY AKHIL JOJO'`
