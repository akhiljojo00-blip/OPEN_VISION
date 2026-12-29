# VISION AirControl 2.0 — Architecture Report

## 1. Skills, Tools & Infrastructure Reuse Matrix

| Existing Capability | Selected Skill / Tool | Intended Use | Reuse vs New | Reason |
|---|---|---|---|---|
| Hand tracking & 21-point landmarks | `core.hand_tracker.HandTracker` (MediaPipe Tasks) | Webcam acquisition & landmark intake | **Reuse** | Avoids duplicate camera capture & model loads |
| Computer vision math | `opencv-python`, `numpy`, stdlib `math` | Feature vectors, trajectory resampling | **Reuse** | Deterministic geometry; no extra AI model needed |
| Desktop safety / lease ownership | `core.input_arbitrator` | Preemption by ULTRON & emergency stop broadcast | **Reuse** | Preserves single safety/arbitration architecture |
| Native desktop UI | `PyQt6` + `gui.theme.C` + `gui.style` | Custom Gesture Studio (`gui/gesture_studio.py`) | **Reuse** | Native VISION design language, zero new UI deps |
| Adaptive gesture engine | `core/aircontrol2/*` | Features, static/dynamic recognizers, trainer, registry, mapper, safety, profiles | **New (isolated)** | Keeps AirControl 1.1 untouched & recoverable |
| Automated testing | Python `unittest` + `QT_QPA_PLATFORM=offscreen` | Unit, integration, Qt smoke tests | **Reuse** | Zero extra test framework dependencies |

No duplicate skills or extra dependencies were installed. No secondary LLM/AI model was added.

## 2. PawVis Reference Adaptation

Referenced [alexandriax/pawvis](https://github.com/alexandriax/pawvis) (MIT) strictly for **conceptual engineering patterns** — velocity-adaptive smoothing, custom trainable gestures, decoupled command mapping, and local-only privacy. No macOS frameworks or source files were copied; implementation is 100% Windows-native Python using MediaPipe, OpenCV, NumPy, and PyQt6.

## 3. Isolated Architecture (`core/aircontrol2/`)

```
MediaPipe HandTracker (existing, untouched)
    │  (timestamp_s, image_landmarks, world_landmarks, handedness, confidence)
    ▼
adaptive_tracking.AdaptiveTracker  ──► adaptive_filter.AdaptiveOneEuroFilter2D
    │  (LandmarkFrame, smooth_xy, TrackingHealth)
    ▼
gesture_features  (24-dim SO(3)-invariant static vector + normalized 32-pt trajectories)
    ├──► static_gesture_recognizer.StaticGestureRecognizer
    └──► dynamic_gesture_recognizer.DynamicGestureRecognizer
            │  (RecognitionResult: NONE → DETECTED → STABLE → ACCEPTED → SUPPRESSED)
            ▼
gesture_safety.GestureSafetyController  ◄── core.input_arbitrator (OWNER_AIRCONTROL)
            │
            ▼
gesture_command_mapper.GestureCommandMapper  (SHADOW: AUTHORIZED, executed=False)
```

Supporting modules:
- `gesture_conflict_detector.py` — pairwise static & dynamic template collision detection
- `gesture_registry.py` — thread-safe CRUD + conflict-gated save
- `gesture_trainer.py` — multi-sample recording, quality scoring, leave-one-out self-validation
- `gesture_profile_manager.py` — versioned `Default`, `Productivity`, `Custom` profiles with atomic JSON import/export
- `gui/gesture_studio.py` — standalone PyQt6 Custom Gesture Studio (not yet wired into `gui/window.py`)

## 4. Integration Boundaries

- Old AirControl (`core/gesture_*.py`, `core/hand_tracker.py`, `actions/gesture_control.py`, `gui/aircontrol_overlay.py`) is **100% untouched**.
- `ultron_enabled`, `manual_hardware_verified`, JARVIS voice, Gmail, and `config/api_keys.json` were **not modified**.
- Default engine mode is `ExecutionMode.SHADOW` (`executed=False`). No physical mouse/keyboard actuation is enabled.
