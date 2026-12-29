# VISION AirControl 2.0 — Benchmark Report

All metrics below are **measured synthetic benchmark results** executed on Windows 11 (Python 3.13.14). **Physical webcam benchmarks are NOT VERIFIED yet.**

## 1. Cursor Smoothing & Jitter (`N = 300`, `±0.008` norm amplitude @ 1920 px)

| Implementation | RMS Error (px) | Avg Filter Latency (µs) |
|---|---|---|
| Raw input | 15.370 px | — |
| AirControl 1.1 `OneEuroFilter` | 1.446 px | 6.83 µs |
| AirControl 2.0 `AdaptiveOneEuroFilter2D` | 1.638 px | 9.22 µs |

*Both cut stationary jitter by ~90% with sub-10 µs latency.*

## 2. Static Gesture Recognition (`N = 40`: 20 rotated Peace + 20 rotated Thumbs Up)

| Metric | AirControl 1.1 | AirControl 2.0 (Shadow) |
|---|---|---|
| Custom static accuracy (synthetic rotated) | N/A (fixed 6 gestures only) | **40 / 40 (100.0%)** |
| Avg per-frame recognition time | 391.70 µs | 4,138.77 µs (4.14 ms) |
| Peak traced Python memory | — | **40.6 KB** |

*4.14 ms is comfortably inside the 33.3 ms (30 FPS) frame budget.*

## 3. Dynamic Gesture Recognition (`N = 20`: 5 trials × 4 patterns)

| Pattern | Measured Result (after straightness guard fix) |
|---|---|
| `builtin_swipe_right` | 5 / 5 |
| `builtin_swipe_left` | 5 / 5 |
| `builtin_circle_cw` | 5 / 5 |
| `builtin_wave` | 5 / 5 |
| **Total** | **20 / 20 (100.0%)** |

*(Initial run scored 10/20 because partial arcs of `circle_cw`/`wave` triggered `swipe_*` early. Adding the `straightness >= 0.85` guard in `classify_trajectory_direction()` eliminated false early triggers and raised accuracy to 20/20.)*

## 4. Not Yet Measured (Requires Physical Hardware)
- Live webcam false-activation / missed-recognition rates
- End-to-end camera-to-cursor physical latency
- Multi-user hand shape / skin-tone / lighting variation
- CPU/GPU utilization over extended continuous webcam runs
