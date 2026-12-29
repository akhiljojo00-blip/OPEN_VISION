# VISION AirControl 2.0 — Milestone 1.1 Test Evidence

Accuracy categories are kept strictly separate — never merged into a single misleading figure.

## 1. Automated Unit, Integration, Security & UI Tests
```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
py -3.13 -m unittest tests.test_aircontrol2 -v
```
- **Result:** **23 / 23 passed** in `0.452s` (`OK`).

## 2. Baseline Regression Suite (AirControl 1.1 + Security)
```powershell
py -3.13 -m unittest tests.test_aircontrol tests.test_security
```
- **Result:** **94 / 94 passed** in `7.029s` (`OK`).

## 3. Held-Out Evaluation Accuracy (Synthetic, Unseen Rotations)
- Training: 5 upright samples per pose (`peace`, `thumbs`, `fist`). LOO scores (no leakage): `1.0000` each.
- Held-out test: 25 unseen 3D-rotated samples per pose (`75` total).
- **Result:** **75 / 75 (100.0%)**, **false activations: 0**, `executed=False` verified on every dispatch record.

## 4. Synthetic Dynamic Benchmark Accuracy
- 5 trials × 4 patterns (`builtin_swipe_right`, `builtin_swipe_left`, `builtin_circle_cw`, `builtin_wave`).
- **Result:** **20 / 20 (100.0%)**.

## 5. Physical Webcam Validation
- **Status:** **NOT VERIFIED** — requires live webcam hardware, real human hands, varied lighting, and user approval.
