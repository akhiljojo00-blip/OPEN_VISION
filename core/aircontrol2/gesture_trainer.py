"""core/aircontrol2/gesture_trainer.py — Multi-sample custom gesture trainer & validator.

Records normalized landmark feature vectors (static) or normalized trajectories (dynamic)
with NO camera video storage. Scores sample quality, lets users reject poor samples,
aggregates templates, and computes leave-one-out self-validation accuracy.
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from typing import List, Optional, Sequence

from core.aircontrol2.gesture_features import (
    FEATURE_DIM,
    classify_trajectory_direction,
    extract_static_features,
    feature_similarity,
    normalize_trajectory,
    trajectory_similarity,
)
from core.aircontrol2.models import (
    GestureDefinition,
    GestureKind,
    GestureSample,
    LandmarkFrame,
)


@dataclass
class TrainingSummary:
    ok: bool
    message: str
    accepted_samples: int
    rejected_samples: int
    validation_score: float
    gesture: Optional[GestureDefinition] = None


class GestureTrainer:
    """Captures, quality-checks, and trains static or dynamic custom gesture templates."""

    def __init__(self, kind: GestureKind = GestureKind.STATIC, min_samples: int = 3) -> None:
        self.kind = kind
        self.min_samples = max(2, int(min_samples))
        self.samples: List[GestureSample] = []

    def clear(self) -> None:
        self.samples.clear()

    def add_static_sample(self, frame: LandmarkFrame) -> GestureSample:
        """Capture one normalized static pose sample with quality scoring."""
        notes: List[str] = []
        q = 1.0
        if frame.confidence < 0.7:
            q -= 0.35
            notes.append(f"Low landmark confidence ({frame.confidence:.2f})")
        if len(frame.image_landmarks) < 21:
            q = 0.0
            notes.append("Incomplete landmarks (<21)")
            feats = None
        else:
            feats = extract_static_features(frame)
            if any(not math.isfinite(v) for v in feats):
                q = 0.0
                notes.append("Non-finite feature value")
            elif frame.world_landmarks is None:
                q -= 0.10
                notes.append("Image landmarks only (no world_landmarks)")

        q = max(0.0, min(1.0, q))
        sample = GestureSample(
            sample_id=f"s_{uuid.uuid4().hex[:6]}",
            kind=GestureKind.STATIC,
            feature_vector=feats,
            quality_score=round(q, 3),
            quality_notes=notes or ["Good quality sample"],
            accepted=q >= 0.55 and feats is not None,
            handedness=frame.handedness,
        )
        self.samples.append(sample)
        return sample

    def add_dynamic_sample(
        self,
        frames: Sequence[LandmarkFrame],
        track_landmark: int = 8,
    ) -> GestureSample:
        """Capture one timestamped dynamic movement sample as a normalized trajectory."""
        notes: List[str] = []
        q = 1.0
        if len(frames) < 6:
            q = 0.0
            notes.append(f"Too few frames ({len(frames)} < 6)")
            sample = GestureSample(
                sample_id=f"d_{uuid.uuid4().hex[:6]}",
                kind=GestureKind.DYNAMIC,
                trajectory=None,
                duration_s=0.0,
                quality_score=0.0,
                quality_notes=notes,
                accepted=False,
            )
            self.samples.append(sample)
            return sample

        duration_s = frames[-1].timestamp_s - frames[0].timestamp_s
        if duration_s < 0.15:
            q -= 0.5
            notes.append(f"Too short ({duration_s:.2f}s < 0.15s)")

        avg_conf = sum(f.confidence for f in frames) / len(frames)
        if avg_conf < 0.7:
            q -= 0.25
            notes.append(f"Low average confidence ({avg_conf:.2f})")

        raw_pts = [
            [f.image_landmarks[track_landmark].x, f.image_landmarks[track_landmark].y, f.image_landmarks[track_landmark].z]
            for f in frames
        ]
        direction = classify_trajectory_direction(raw_pts)
        if direction == "stationary":
            q -= 0.6
            notes.append("Insufficient movement (stationary)")

        norm_traj = normalize_trajectory(raw_pts, target_len=32)
        q = max(0.0, min(1.0, q))
        sample = GestureSample(
            sample_id=f"d_{uuid.uuid4().hex[:6]}",
            kind=GestureKind.DYNAMIC,
            trajectory=norm_traj,
            duration_s=round(max(0.0, duration_s), 3),
            quality_score=round(q, 3),
            quality_notes=notes or [f"Good sample ({direction}, {duration_s:.2f}s)"],
            accepted=q >= 0.55 and bool(norm_traj),
            handedness=frames[0].handedness,
        )
        self.samples.append(sample)
        return sample

    def set_sample_accepted(self, sample_id: str, accepted: bool) -> bool:
        for s in self.samples:
            if s.sample_id == sample_id:
                s.accepted = bool(accepted)
                return True
        return False

    def remove_sample(self, sample_id: str) -> bool:
        before = len(self.samples)
        self.samples = [s for s in self.samples if s.sample_id != sample_id]
        return len(self.samples) < before

    def train(self, target: GestureDefinition) -> TrainingSummary:
        """Aggregate accepted samples into `target` and compute leave-one-out self-validation."""
        accepted = [s for s in self.samples if s.accepted and s.kind == self.kind]
        rejected = len(self.samples) - len(accepted)
        if len(accepted) < self.min_samples:
            return TrainingSummary(
                ok=False,
                message=f"Need at least {self.min_samples} accepted samples (have {len(accepted)}).",
                accepted_samples=len(accepted),
                rejected_samples=rejected,
                validation_score=0.0,
            )

        if self.kind == GestureKind.STATIC:
            vecs = [s.feature_vector for s in accepted if s.feature_vector and len(s.feature_vector) == FEATURE_DIM]
            if len(vecs) < self.min_samples:
                return TrainingSummary(False, "Insufficient valid static feature vectors.", len(vecs), rejected, 0.0)
            n = len(vecs)
            mean = [sum(v[i] for v in vecs) / n for i in range(FEATURE_DIM)]
            std = [
                max(0.04, math.sqrt(sum((v[i] - mean[i]) ** 2 for v in vecs) / n))
                for i in range(FEATURE_DIM)
            ]
            # Leave-one-out self-validation (strictly no data leakage: o_mean & o_std exclude vecs[idx])
            loo_scores = []
            for idx in range(n):
                others = [vecs[j] for j in range(n) if j != idx]
                on = len(others)
                o_mean = [sum(v[i] for v in others) / on for i in range(FEATURE_DIM)]
                o_std = [
                    max(0.04, math.sqrt(sum((v[i] - o_mean[i]) ** 2 for v in others) / on))
                    for i in range(FEATURE_DIM)
                ]
                loo_scores.append(feature_similarity(vecs[idx], o_mean, std=o_std, orientation_tolerance=target.orientation_tolerance))
            val_score = sum(loo_scores) / len(loo_scores)
            target.feature_mean = [round(x, 5) for x in mean]
            target.feature_std = [round(x, 5) for x in std]
            target.sample_count = n
            target.validation_score = round(val_score, 4)
            return TrainingSummary(
                ok=True,
                message=f"Trained static gesture '{target.name}' from {n} samples (self-validation: {val_score:.2%}).",
                accepted_samples=n,
                rejected_samples=rejected,
                validation_score=round(val_score, 4),
                gesture=target,
            )

        # Dynamic gesture aggregation
        trajs = [s.trajectory for s in accepted if s.trajectory and len(s.trajectory) == 32]
        if len(trajs) < self.min_samples:
            return TrainingSummary(False, "Insufficient valid dynamic trajectories.", len(trajs), rejected, 0.0)
        n = len(trajs)
        dim = len(trajs[0][0])
        mean_traj = [
            [sum(t[i][k] for t in trajs) / n for k in range(dim)]
            for i in range(32)
        ]
        mean_traj = normalize_trajectory(mean_traj, target_len=32)
        loo_scores = []
        for idx in range(n):
            others = [trajs[j] for j in range(n) if j != idx]
            o_mean = normalize_trajectory(
                [[sum(t[i][k] for t in others) / len(others) for k in range(dim)] for i in range(32)],
                target_len=32,
            )
            loo_scores.append(trajectory_similarity(trajs[idx], o_mean))
        val_score = sum(loo_scores) / len(loo_scores)
        target.trajectory_template = [[round(c, 5) for c in pt] for pt in mean_traj]
        target.direction_hint = classify_trajectory_direction(mean_traj)
        target.sample_count = n
        target.validation_score = round(val_score, 4)
        return TrainingSummary(
            ok=True,
            message=f"Trained dynamic gesture '{target.name}' ({target.direction_hint}) from {n} samples (self-validation: {val_score:.2%}).",
            accepted_samples=n,
            rejected_samples=rejected,
            validation_score=round(val_score, 4),
            gesture=target,
        )
