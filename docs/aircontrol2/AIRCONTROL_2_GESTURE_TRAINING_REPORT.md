# VISION AirControl 2.0 — Gesture Training Report

## 1. Training Pipeline (No Video Stored)

`core/aircontrol2/gesture_trainer.py` stores **only normalized landmark feature vectors (static) or normalized 32-point trajectories (dynamic)** — never raw camera frames or videos.

### Static Pose Training
1. User records multiple frames of a pose via `GestureTrainer.add_static_sample(frame)`.
2. Each sample receives a quality score (`0.0–1.0`): penalizes low confidence (`< 0.70`), incomplete landmarks (`< 21`), non-finite values, or missing `world_landmarks`.
3. Users can inspect and reject poor samples in Gesture Studio.
4. `train()` computes per-feature mean and std (with `0.04` floor) and leave-one-out (LOO) self-validation similarity.

### Dynamic Movement Training
1. User records timestamped movement sequences via `GestureTrainer.add_dynamic_sample(frames)`.
2. Rejects sequences with `< 6` frames, `< 0.15s` duration, low confidence, or stationary motion.
3. Normalizes translation, scale (unit bounding radius), and resamples to 32 points via arc-length interpolation.
4. Computes mean template, inferred `direction_hint` (`swipe_*`, `circle_cw`, `circle_ccw`, `wave`), and LOO self-validation score.

## 2. Conflict Detection Before Saving

`GestureRegistry.save()` automatically invokes `detect_conflicts()`:
- `MEDIUM`: similarity `>= 0.78`
- `HIGH`: similarity `>= 0.85` (blocks save unless explicitly acknowledged)
- `CRITICAL`: similarity `>= 0.93` (blocks save unless explicitly acknowledged)

## 3. Gesture Studio Screenshot

Captured offscreen (`QT_QPA_PLATFORM=offscreen`):

![Gesture Studio Shadow Mode](screenshots/gesture_studio_shadow.png)
