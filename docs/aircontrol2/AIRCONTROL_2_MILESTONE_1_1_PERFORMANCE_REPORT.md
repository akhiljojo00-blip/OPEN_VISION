# VISION AirControl 2.0 — Milestone 1.1 Performance Report

**Environment:** Windows 11 (`10.0.26300`), Python `3.13.17`, 12 logical CPUs, 15.64 GB RAM (CPU pipeline).

## 1. Irregular-Interval Soak Test (`2,000` frames, `dt ∈ [16ms, 95ms]`, periodic tracking loss)
- Wall-clock time: **`3.11 s`**
- Per-frame processing latency: **`p50 = 1.49 ms`**, **`p95 = 2.44 ms`**, **`p99 = 3.26 ms`**, **`max = 6.21 ms`** (30 FPS budget: `33.3 ms`)
- Traced Python memory: delta **`+165.0 KB`**, peak **`185.8 KB`**

## 2. Cursor Jitter Comparison (`N = 300`, `±0.008` norm @ 1920 px)

| Condition | Raw RMS (px) | AirControl 1.1 `OneEuroFilter` | AirControl 2.0 `AdaptiveOneEuroFilter2D` |
|---|---|---|---|
| Regular 30 FPS (`dt=33ms`) | 15.370 px | **1.446 px** (6.83 µs) | 1.638 px (9.22 µs) |
| Irregular (`dt=16–95ms`) | 15.370 px | **2.660 px** | 3.056 px |

*Honest comparison:* AirControl 1.1 achieved slightly lower stationary RMS jitter because AirControl 2.0 uses a slightly higher `min_cutoff` (`0.9` vs `0.8`) and `beta` (`0.02` vs `0.015`) favoring responsiveness. Both reduce raw jitter by ~80–90% in under 10 µs.

## 3. Not Yet Measured
- Physical webcam `VideoCapture.read()` latency and live MediaPipe CPU/GPU utilization over multi-hour sessions remain **NOT VERIFIED**.
