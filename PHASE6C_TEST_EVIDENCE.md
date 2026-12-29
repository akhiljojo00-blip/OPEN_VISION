# VISION — Phase 6C Test Evidence & Integrity Hashes

**Date:** 2026-12-24  
**Python:** `py -3.13` (`Python 3.13.17`)

---

## 1. Test Commands & Actual Results

| Command | Passed | Failed | Errors | Skipped | Exit | Notes |
|---|---:|---:|---:|---:|---:|---|
| `py -3.13 -m providers._tests` | **100** | 0 | 0 | 0 | **0** | Includes new assertion: `production api_keys.json untouched by provider tests` (`UNCHANGED=True`). |
| `py -3.13 scratch/run_isolated_p6c.py` (15 suites incl. `test_phase6c_integration`, temp `AuditLog`) | **156** | 0 | 0 | 0 | **0** | `8.427 s` (`9.358 s` total). Printed `[6C SSE] cancel_cleanup_ms=1.472 total_ms=178.448 disconnected=True`. |
| **Combined Total** | **256** | **0** | **0** | **0** | **0** | Zero skipped, zero failures. |
| `QT_QPA_PLATFORM=offscreen py -3.13 scratch/qt_smoke.py` | PASS | 0 | 0 | 0 | **0** | `QT_HUD_OK ms=188.1 text='ULTRON RESTRICTED · RUNNING — opening notepad' pill_vis=True stop_vis=True clicked=[1] hidden_after_idle=True`. |
| `py -3.13 -c "... action_loader.discover_actions(Path('actions'))"` | PASS | 0 | 0 | 0 | **0** | `TOTAL=21`, `HAS_VISION_TASK=True`. |
| `py -3.13 -c "import sys, main; ..."` | PASS | 0 | 0 | 0 | **0** | `ULTRON_IMPORTED_ON_MAIN=False` (zero startup overhead). |
| `py -3.13 -m py_compile main.py ui.py gui/window.py actions/vision_task.py memory/config_manager.py core/ultron/router.py` | PASS | 0 | 0 | 0 | **0** | Clean syntax compile. |

---

## 2. Configuration & Untouched File Integrity Hashes (Before == After)

| File | SHA-256 (Baseline & Post-6C) | Status |
|---|---|---|
| `config/api_keys.json` | `6F5727F03676EFD908B929E6CA6397B66ADF83BCE5755F0465DFA95016F01FA8` | **IDENTICAL** |
| `config/api_keys.json.bak` | `6F5727F03676EFD908B929E6CA6397B66ADF83BCE5755F0465DFA95016F01FA8` | **IDENTICAL** |
| `core/gemini.py` | `C92B911EB55CF8B42970ED84DFF5FC24335D5B310A12A0DA21315A9B1C455097` | **IDENTICAL** |
| `gui/overlays.py` | `124226140A129196C084F2A820BBEB9FDA7761CE2F711CBE1312FD878F99A5D5` | **IDENTICAL** |
| `core/gesture_controller.py` | `9FFD634D7EA3072A996B0354A61B7AA421E9C257BCE3F323FA85CF588CD04421` | **IDENTICAL** |
| `ui.py.bak` | `C76CEE3D2FD0870ED78F8FBB375C7718E78A6E1634726B567B411577B2FC47C4` | **IDENTICAL** |
| `gui/window.py.bak` | `A92F6AE7697B306C12D3630F01AE5661BAAD8FC7269EF5E4EE324D999561A254` | **IDENTICAL** |
| `memory/ultron_audit.db` | `2C93C2320AC240F6D72A56248DEE485E69A168B931422E0B00D4FC811A3814C8` | **IDENTICAL** |
| `LICENSE` | `46089D78B1244DC7080E7DA468E1C63C5A8CFE70C10B75870109C6E6D7458E6F` | **IDENTICAL** |

*Physical hardware tests and live external-network provider tests remain **NOT RUN** (see `PHASE6C_MANUAL_VALIDATION_CHECKLIST.md`).*
