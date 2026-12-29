"""core/aircontrol2/gesture_registry.py — Thread-safe registry of built-in & custom gestures."""
from __future__ import annotations

import copy
import threading
import uuid
from typing import Dict, List, Optional, Tuple

from core.aircontrol2.gesture_conflict_detector import detect_conflicts
from core.aircontrol2.models import CollisionSeverity, CollisionWarning, GestureDefinition, GestureKind


def build_builtin_dynamic_gestures() -> Dict[str, GestureDefinition]:
    """Provide optional dynamic gesture templates (observe-only `none` by default; no app launches)."""
    defs = [
        GestureDefinition(
            gesture_id="builtin_swipe_right",
            name="Swipe Right",
            description="Optional horizontal hand sweep to the right (observe-only by default).",
            kind=GestureKind.DYNAMIC,
            enabled=True,
            builtin=True,
            command_id="none",
            min_confidence=0.80,
            cooldown_ms=700,
            direction_hint="swipe_right",
        ),
        GestureDefinition(
            gesture_id="builtin_swipe_left",
            name="Swipe Left",
            description="Optional horizontal hand sweep to the left (observe-only by default).",
            kind=GestureKind.DYNAMIC,
            enabled=True,
            builtin=True,
            command_id="none",
            min_confidence=0.80,
            cooldown_ms=700,
            direction_hint="swipe_left",
        ),
        GestureDefinition(
            gesture_id="builtin_circle_cw",
            name="Circle Clockwise",
            description="Optional clockwise circular fingertip gesture (observe-only by default).",
            kind=GestureKind.DYNAMIC,
            enabled=True,
            builtin=True,
            command_id="none",
            min_confidence=0.80,
            cooldown_ms=650,
            direction_hint="circle_cw",
        ),
        GestureDefinition(
            gesture_id="builtin_wave",
            name="Wave",
            description="Optional side-to-side wave gesture (observe-only by default).",
            kind=GestureKind.DYNAMIC,
            enabled=True,
            builtin=True,
            command_id="safe_park",
            min_confidence=0.80,
            cooldown_ms=1000,
            direction_hint="wave",
        ),
    ]
    return {g.gesture_id: g for g in defs}


class GestureRegistry:
    """Thread-safe CRUD store for GestureDefinitions with conflict checks."""

    def __init__(self, initial: Optional[Dict[str, GestureDefinition]] = None) -> None:
        self._lock = threading.RLock()
        self._gestures: Dict[str, GestureDefinition] = dict(initial or {})

    def list_all(self, kind: Optional[GestureKind] = None, enabled_only: bool = False) -> List[GestureDefinition]:
        with self._lock:
            out = []
            for g in self._gestures.values():
                if kind is not None and g.kind != kind:
                    continue
                if enabled_only and not g.enabled:
                    continue
                out.append(copy.deepcopy(g))
            return out

    def get(self, gesture_id: str) -> Optional[GestureDefinition]:
        with self._lock:
            g = self._gestures.get(gesture_id)
            return copy.deepcopy(g) if g is not None else None

    def check_conflicts(self, candidate: GestureDefinition) -> List[CollisionWarning]:
        with self._lock:
            return detect_conflicts(candidate, self._gestures.values())

    def save(
        self,
        gesture: GestureDefinition,
        *,
        acknowledge_conflicts: bool = False,
    ) -> Tuple[bool, List[CollisionWarning], str]:
        """Validate and save a gesture. Blocks invalid templates & unacknowledged HIGH/CRITICAL collisions."""
        candidate = copy.deepcopy(gesture)
        try:
            candidate.validate()
        except ValueError as exc:
            return False, [], f"Invalid gesture template: {exc}"

        with self._lock:
            warnings = detect_conflicts(candidate, self._gestures.values())
            severe = [
                w for w in warnings
                if w.severity in (CollisionSeverity.HIGH, CollisionSeverity.CRITICAL)
                and w.gesture_b_id not in candidate.acknowledged_conflicts
            ]
            if severe and not acknowledge_conflicts:
                names = ", ".join(w.gesture_b_name for w in severe)
                return False, warnings, f"Conflict warning with: {names}. Adjust pose or acknowledge to save."
            if severe and acknowledge_conflicts:
                for w in severe:
                    if w.gesture_b_id not in candidate.acknowledged_conflicts:
                        candidate.acknowledged_conflicts.append(w.gesture_b_id)
            self._gestures[candidate.gesture_id] = candidate
            return True, warnings, f"Saved gesture '{candidate.name}'."

    def duplicate(self, gesture_id: str, new_name: Optional[str] = None) -> Optional[GestureDefinition]:
        with self._lock:
            orig = self._gestures.get(gesture_id)
            if orig is None:
                return None
            dup = copy.deepcopy(orig)
            dup.gesture_id = f"custom_{uuid.uuid4().hex[:8]}"
            dup.name = new_name or f"{orig.name} (Copy)"
            dup.builtin = False
            dup.enabled = False  # Disabled by default to prevent immediate collision
            self._gestures[dup.gesture_id] = dup
            return copy.deepcopy(dup)

    def set_enabled(self, gesture_id: str, enabled: bool) -> bool:
        with self._lock:
            g = self._gestures.get(gesture_id)
            if g is None:
                return False
            g.enabled = bool(enabled)
            return True

    def delete(self, gesture_id: str) -> bool:
        with self._lock:
            return self._gestures.pop(gesture_id, None) is not None

    def replace_all(self, gestures: Dict[str, GestureDefinition]) -> None:
        with self._lock:
            self._gestures = {k: copy.deepcopy(v) for k, v in gestures.items()}

    def snapshot(self) -> Dict[str, GestureDefinition]:
        with self._lock:
            return {k: copy.deepcopy(v) for k, v in self._gestures.items()}
