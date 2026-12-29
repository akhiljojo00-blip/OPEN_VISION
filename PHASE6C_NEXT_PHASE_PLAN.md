# VISION — Phase 6C Next-Phase Plan (Phase 6D Scope)

## 1. Remaining Blockers Before Unrestricted Autonomy
- **`F6A-18` (Blocking):** All 8 physical-hardware & live validation checks in `PHASE6C_MANUAL_VALIDATION_CHECKLIST.md`.
- **`F6A-17` (Non-blocking hygiene):** Run `supply-chain-risk-auditor/scripts/collect.py` once `uv` and authenticated `gh` are available; pin critical deps (`pyautogui`, `pyperclip`, `pywinauto`, etc.).

## 2. Recommended Phase 6D Scope
1. Execute the manual validation checklist with the user on real desktop apps (Notepad, Explorer, Chrome/Edge, WhatsApp Web).
2. Tune OCR/Set-of-Marks fallback accuracy and `detect_new_dialogs()` false-positive thresholds from real desktop sessions.
3. Run authorized live provider benchmarks across Gemini + any user-configured providers (xAI, OpenRouter, NVIDIA NIM, Hugging Face) and save verified selections to `memory/model_selection.json`.
4. Add a concise `test_phase6c_gui_real` manual/CI check if Qt GUI regression automation grows.
5. **Only after** every physical safety gate passes with documented human sign-off should a separate decision evaluate lifting `manual_hardware_verified=False`.
