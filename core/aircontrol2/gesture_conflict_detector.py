"""core/aircontrol2/gesture_conflict_detector.py — Template collision detection.

Compares candidate static/dynamic gestures against all existing gesture templates
before saving so overlapping gestures are flagged clearly with severity and guidance.
"""
from __future__ import annotations

from typing import Iterable, List

from core.aircontrol2.gesture_features import (
    feature_similarity,
    normalize_trajectory,
    trajectory_similarity,
)
from core.aircontrol2.models import CollisionSeverity, CollisionWarning, GestureDefinition, GestureKind


def _severity_for(sim: float) -> CollisionSeverity:
    if sim >= 0.93:
        return CollisionSeverity.CRITICAL
    if sim >= 0.85:
        return CollisionSeverity.HIGH
    if sim >= 0.78:
        return CollisionSeverity.MEDIUM
    return CollisionSeverity.LOW


def _recommendation(kind: GestureKind, sev: CollisionSeverity, other_name: str) -> str:
    if kind == GestureKind.STATIC:
        if sev in (CollisionSeverity.CRITICAL, CollisionSeverity.HIGH):
            return (
                f"Very likely to collide with '{other_name}'. Use a more distinct finger "
                "pose, raise min_confidence, or disable the conflicting gesture."
            )
        return (
            f"Moderate similarity to '{other_name}'. Consider lowering orientation_tolerance "
            "or increasing stable_frames."
        )
    if sev in (CollisionSeverity.CRITICAL, CollisionSeverity.HIGH):
        return (
            f"Trajectory closely matches '{other_name}'. Record a clearer direction/shape "
            "or increase cooldown / min_confidence."
        )
    return f"Partial trajectory overlap with '{other_name}'. Test both in Shadow Preview."


def detect_conflicts(
    candidate: GestureDefinition,
    existing: Iterable[GestureDefinition],
    min_warn_similarity: float = 0.78,
) -> List[CollisionWarning]:
    """Return CollisionWarning list for any existing gesture overlapping `candidate`."""
    warnings: List[CollisionWarning] = []
    for other in existing:
        if other.gesture_id == candidate.gesture_id or not other.enabled:
            continue
        if other.kind != candidate.kind:
            continue

        sim = 0.0
        if candidate.kind == GestureKind.STATIC:
            if candidate.feature_mean and other.feature_mean:
                sim = feature_similarity(
                    candidate.feature_mean,
                    other.feature_mean,
                    std=other.feature_std,
                    orientation_tolerance=max(candidate.orientation_tolerance, other.orientation_tolerance),
                )
        else:
            if candidate.trajectory_template and other.trajectory_template:
                ta = normalize_trajectory(candidate.trajectory_template)
                tb = normalize_trajectory(other.trajectory_template)
                sim = trajectory_similarity(ta, tb)
            elif candidate.direction_hint and candidate.direction_hint == other.direction_hint:
                sim = 0.88

        if sim >= min_warn_similarity:
            sev = _severity_for(sim)
            warnings.append(
                CollisionWarning(
                    gesture_a_id=candidate.gesture_id,
                    gesture_a_name=candidate.name,
                    gesture_b_id=other.gesture_id,
                    gesture_b_name=other.name,
                    kind=candidate.kind,
                    similarity=round(sim, 4),
                    severity=sev,
                    recommendation=_recommendation(candidate.kind, sev, other.name),
                )
            )
    warnings.sort(key=lambda w: w.similarity, reverse=True)
    return warnings
