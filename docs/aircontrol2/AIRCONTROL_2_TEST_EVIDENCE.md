# VISION AirControl 2.0 — Test Evidence

## Executed Commands & Actual Results

### 1. AirControl 2.0 Test Suite (`tests/test_aircontrol2.py`)
```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
py -3.13 -m unittest tests.test_aircontrol2 -v
```
- **Result:** **13 / 13 passed** in `1.342s` (`OK`).
- Covered: malformed/non-monotonic/stale timestamps, jitter smoothing & step tracking, loss/low-confidence/stall/reacquisition, 3D rotation invariance, static Peace vs Thumbs Up training & lifecycle stages (`DETECTED → STABLE → ACCEPTED → SUPPRESSED`), wave/circle/swipe classification, dynamic shadow authorization (`executed=False`), conflict gate blocking unacknowledged HIGH/CRITICAL collisions, URL scheme rejection & training lockout, `InputArbitrator` ULTRON preemption & emergency stop, profile export/import schema validation, and headless Qt `GestureStudioWidget` smoke test.

### 2. Existing AirControl 1.1 & Security Regression Suite
```powershell
py -3.13 -m unittest tests.test_aircontrol tests.test_security
```
- **Result:** **94 / 94 passed** in `10.679s` (`OK`).
- Zero regressions to existing AirControl 1.1 or security remediations.

### 3. Gesture Studio Screenshot Evidence
- Saved at: `docs/aircontrol2/screenshots/gesture_studio_shadow.png` (15,143 bytes, captured with `QT_QPA_PLATFORM=offscreen`).

### 4. Not Yet Verified
- Live physical webcam capture, multi-user testing, and physical desktop actuation remain **NOT VERIFIED** pending user approval for a live validation phase.
