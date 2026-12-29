# VISION AirControl 2.0 — Manual Hardware Validation Checklist

> Milestone 1 runs in **SHADOW / TRAINING / PARKED** mode only. Complete this checklist with your physical webcam before approving live desktop actuation.

- [ ] Launch `GestureStudioWidget` with live MediaPipe `HandTracker` frames fed onto the Qt thread via signal.
- [ ] Verify open-palm activation and safe-park dwell behavior under normal desk lighting.
- [ ] Verify tracking under harsh backlighting, dim light, and side lighting.
- [ ] Record 5 samples of a custom static pose (e.g., Peace Sign); inspect quality scores and reject any poor sample.
- [ ] Train and verify leave-one-out self-validation score (`>= 0.85`).
- [ ] Record 5 samples of a custom dynamic gesture (e.g., Circle or Wave); confirm `direction_hint` matches intent.
- [ ] Attempt to save a duplicate pose; confirm the HIGH/CRITICAL conflict banner blocks saving until acknowledged or adjusted.
- [ ] Test **Shadow Observation** mode: verify `DETECTED → STABLE → ACCEPTED → AUTHORIZED` transitions appear with `EXECUTED: NO` and zero desktop input.
- [ ] Test **Training Lockout** mode: confirm no commands are authorized while recording samples.
- [ ] Trigger **EMERGENCY STOP / PARK** button and `input_arbitrator.trigger_emergency_stop()`; verify immediate parking.
- [ ] Test camera unplug / occlusion recovery; verify health transitions `HEALTHY → LOST → REACQUIRING → HEALTHY` without exceptions.
- [ ] Measure live end-to-end camera-to-recognition latency and CPU/RAM usage over a 15-minute session.
- [ ] Test multi-monitor setups with differing Windows DPI scaling (if applicable).
