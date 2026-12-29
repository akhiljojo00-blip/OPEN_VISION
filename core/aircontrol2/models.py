"""core/aircontrol2/models.py — Typed data models for VISION AirControl 2.0.

All recognition runs strictly on normalized landmark features and timestamped
sequences — no raw camera video is stored by default.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
MAX_TRAJECTORY_POINTS = 128
EXPECTED_FEATURE_DIM = 24


def validate_safe_id(raw_id: Any, field_name: str = "id") -> str:
    """Validate an identifier is safe against path traversal and injection."""
    if not isinstance(raw_id, str):
        raise ValueError(f"Invalid {field_name}: expected string.")
    val = raw_id.strip()
    if not _SAFE_ID_RE.match(val):
        raise ValueError(f"Invalid {field_name} {raw_id!r}: must match [A-Za-z0-9_-] (1..64 chars).")
    return val


def _finite_float(val: Any, default: float, lo: float, hi: float, field_name: str) -> float:
    if isinstance(val, bool):
        raise ValueError(f"Invalid {field_name}: boolean is not a valid number.")
    try:
        f = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field_name}: {val!r}") from exc
    if not math.isfinite(f):
        raise ValueError(f"Invalid {field_name}: must be finite, got {val!r}.")
    return max(lo, min(hi, f))


def _finite_int(val: Any, default: int, lo: int, hi: int, field_name: str) -> int:
    if isinstance(val, bool):
        raise ValueError(f"Invalid {field_name}: boolean is not a valid integer.")
    if isinstance(val, float) and not math.isfinite(val):
        raise ValueError(f"Invalid {field_name}: must be finite, got {val!r}.")
    try:
        i = int(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field_name}: {val!r}") from exc
    return max(lo, min(hi, i))


def validate_feature_vector(vec: Any, field_name: str = "feature_vector", *, allow_none: bool = True) -> Optional[List[float]]:
    if vec is None:
        if allow_none:
            return None
        raise ValueError(f"{field_name} cannot be None.")
    if not isinstance(vec, (list, tuple)) or len(vec) != EXPECTED_FEATURE_DIM:
        raise ValueError(f"{field_name} must be a list of {EXPECTED_FEATURE_DIM} numbers.")
    out: List[float] = []
    for item in vec:
        if isinstance(item, bool):
            raise ValueError(f"{field_name} contains boolean value.")
        try:
            f = float(item)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} contains non-numeric value: {item!r}") from exc
        if not math.isfinite(f):
            raise ValueError(f"{field_name} contains non-finite value: {item!r}")
        out.append(f)
    return out


def validate_trajectory(traj: Any, field_name: str = "trajectory_template", *, allow_none: bool = True) -> Optional[List[List[float]]]:
    if traj is None:
        if allow_none:
            return None
        raise ValueError(f"{field_name} cannot be None.")
    if not isinstance(traj, (list, tuple)):
        raise ValueError(f"{field_name} must be a list of points.")
    if len(traj) < 2 or len(traj) > MAX_TRAJECTORY_POINTS:
        raise ValueError(f"{field_name} must contain 2..{MAX_TRAJECTORY_POINTS} points.")
    out: List[List[float]] = []
    dim: Optional[int] = None
    for pt in traj:
        if not isinstance(pt, (list, tuple)) or len(pt) not in (2, 3):
            raise ValueError(f"{field_name} points must have length 2 or 3.")
        if dim is None:
            dim = len(pt)
        elif len(pt) != dim:
            raise ValueError(f"{field_name} points must have consistent dimensionality.")
        coords: List[float] = []
        for c in pt:
            if isinstance(c, bool):
                raise ValueError(f"{field_name} contains boolean coordinate.")
            try:
                f = float(c)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{field_name} contains non-numeric coordinate: {c!r}") from exc
            if not math.isfinite(f):
                raise ValueError(f"{field_name} contains non-finite coordinate: {c!r}")
            coords.append(f)
        out.append(coords)
    return out


class ExecutionMode(str, Enum):
    """Operating mode of the AirControl 2.0 engine."""
    SHADOW = "shadow"      # Observe, classify, authorize in simulation only (no desktop input)
    TRAINING = "training"  # Sample recording only; command dispatch is completely locked out
    PARKED = "parked"      # Safely paused / waiting for explicit activation or resume


class GestureKind(str, Enum):
    STATIC = "static"
    DYNAMIC = "dynamic"


class GestureStage(str, Enum):
    """Explicit lifecycle stages distinguishing detection from execution."""
    NONE = "none"
    DETECTED = "detected"        # Single frame matched template above threshold
    STABLE = "stable"            # Held consistently across required frames / hold duration
    ACCEPTED = "accepted"        # Passed cooldown, deduplication, and safety gates
    AUTHORIZED = "authorized"    # Command mapped and permitted (awaiting or simulated execution)
    EXECUTED = "executed"        # Actually executed (never emitted in SHADOW or TRAINING mode)
    SUPPRESSED = "suppressed"    # Blocked by cooldown, conflict, training lock, or safety gate


class CollisionSeverity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True)
class Landmark3D:
    """Single 3D hand landmark in either normalized image or metric world space."""
    x: float
    y: float
    z: float


@dataclass(frozen=True)
class LandmarkFrame:
    """One timestamped hand-tracking observation adapted from MediaPipe Tasks."""
    timestamp_s: float
    image_landmarks: Tuple[Landmark3D, ...]
    world_landmarks: Optional[Tuple[Landmark3D, ...]] = None
    handedness: str = "Unknown"  # "Left" | "Right" | "Unknown"
    confidence: float = 1.0


@dataclass
class GestureSample:
    """Normalized feature sample recorded during Gesture Studio training."""
    sample_id: str
    kind: GestureKind
    feature_vector: Optional[List[float]] = None          # For static poses
    trajectory: Optional[List[List[float]]] = None        # For dynamic movements (N x 3)
    duration_s: float = 0.0
    quality_score: float = 1.0
    quality_notes: List[str] = field(default_factory=list)
    accepted: bool = True
    handedness: str = "Unknown"


@dataclass
class GestureDefinition:
    """User-visible gesture template and recognition parameters."""
    gesture_id: str
    name: str
    description: str
    kind: GestureKind
    enabled: bool = True
    builtin: bool = False
    command_id: str = ""
    sensitivity: float = 1.0            # 0.2 .. 2.0
    min_confidence: float = 0.72        # 0.3 .. 0.99
    hold_duration_ms: int = 180         # 0 .. 3000
    cooldown_ms: int = 600              # 100 .. 5000
    stable_frames: int = 3              # 1 .. 15
    orientation_tolerance: float = 0.5  # 0.0 (strict) .. 1.0 (loose)
    # Learned template data (normalized features only — no video/images)
    feature_mean: Optional[List[float]] = None
    feature_std: Optional[List[float]] = None
    trajectory_template: Optional[List[List[float]]] = None
    direction_hint: str = ""            # e.g. "swipe_left", "swipe_right", "up", "down", "circle_cw", "circle_ccw", "wave"
    sample_count: int = 0
    validation_score: float = 0.0
    acknowledged_conflicts: List[str] = field(default_factory=list)

    def validate(self) -> None:
        """Strictly validate fields, numeric finiteness, and template dimensions."""
        validate_safe_id(self.gesture_id, "gesture_id")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Gesture name cannot be empty.")
        self.sensitivity = _finite_float(self.sensitivity, 1.0, 0.2, 2.0, "sensitivity")
        self.min_confidence = _finite_float(self.min_confidence, 0.72, 0.3, 0.99, "min_confidence")
        self.hold_duration_ms = _finite_int(self.hold_duration_ms, 180, 0, 3000, "hold_duration_ms")
        self.cooldown_ms = _finite_int(self.cooldown_ms, 600, 100, 5000, "cooldown_ms")
        self.stable_frames = _finite_int(self.stable_frames, 3, 1, 15, "stable_frames")
        self.orientation_tolerance = _finite_float(self.orientation_tolerance, 0.5, 0.0, 1.0, "orientation_tolerance")
        self.sample_count = _finite_int(self.sample_count, 0, 0, 10000, "sample_count")
        self.validation_score = _finite_float(self.validation_score, 0.0, 0.0, 1.0, "validation_score")
        self.feature_mean = validate_feature_vector(self.feature_mean, "feature_mean", allow_none=True)
        self.feature_std = validate_feature_vector(self.feature_std, "feature_std", allow_none=True)
        if self.feature_std is not None and any(s <= 0.0 for s in self.feature_std):
            raise ValueError("feature_std values must be strictly positive.")
        self.trajectory_template = validate_trajectory(self.trajectory_template, "trajectory_template", allow_none=True)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gesture_id": self.gesture_id,
            "name": self.name,
            "description": self.description,
            "kind": self.kind.value,
            "enabled": bool(self.enabled),
            "builtin": bool(self.builtin),
            "command_id": self.command_id,
            "sensitivity": float(self.sensitivity),
            "min_confidence": float(self.min_confidence),
            "hold_duration_ms": int(self.hold_duration_ms),
            "cooldown_ms": int(self.cooldown_ms),
            "stable_frames": int(self.stable_frames),
            "orientation_tolerance": float(self.orientation_tolerance),
            "feature_mean": self.feature_mean,
            "feature_std": self.feature_std,
            "trajectory_template": self.trajectory_template,
            "direction_hint": self.direction_hint,
            "sample_count": int(self.sample_count),
            "validation_score": float(self.validation_score),
            "acknowledged_conflicts": list(self.acknowledged_conflicts),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GestureDefinition":
        if not isinstance(data, dict):
            raise ValueError("Gesture definition must be an object.")
        if "gesture_id" not in data:
            raise ValueError("Missing required field: 'gesture_id'.")
        gid = validate_safe_id(data["gesture_id"], "gesture_id")
        kind_raw = str(data.get("kind", "static")).lower()
        if kind_raw not in ("static", "dynamic"):
            raise ValueError(f"Invalid gesture kind: {kind_raw!r}")
        kind = GestureKind.DYNAMIC if kind_raw == "dynamic" else GestureKind.STATIC
        ack = data.get("acknowledged_conflicts") or []
        if not isinstance(ack, list):
            raise ValueError("'acknowledged_conflicts' must be a list.")
        g = cls(
            gesture_id=gid,
            name=str(data.get("name", gid)),
            description=str(data.get("description", "")),
            kind=kind,
            enabled=bool(data.get("enabled", True)),
            builtin=bool(data.get("builtin", False)),
            command_id=str(data.get("command_id", "")),
            sensitivity=_finite_float(data.get("sensitivity", 1.0), 1.0, 0.2, 2.0, "sensitivity"),
            min_confidence=_finite_float(data.get("min_confidence", 0.72), 0.72, 0.3, 0.99, "min_confidence"),
            hold_duration_ms=_finite_int(data.get("hold_duration_ms", 180), 180, 0, 3000, "hold_duration_ms"),
            cooldown_ms=_finite_int(data.get("cooldown_ms", 600), 600, 100, 5000, "cooldown_ms"),
            stable_frames=_finite_int(data.get("stable_frames", 3), 3, 1, 15, "stable_frames"),
            orientation_tolerance=_finite_float(data.get("orientation_tolerance", 0.5), 0.5, 0.0, 1.0, "orientation_tolerance"),
            feature_mean=validate_feature_vector(data.get("feature_mean"), "feature_mean", allow_none=True),
            feature_std=validate_feature_vector(data.get("feature_std"), "feature_std", allow_none=True),
            trajectory_template=validate_trajectory(data.get("trajectory_template"), "trajectory_template", allow_none=True),
            direction_hint=str(data.get("direction_hint", "")),
            sample_count=_finite_int(data.get("sample_count", 0), 0, 0, 10000, "sample_count"),
            validation_score=_finite_float(data.get("validation_score", 0.0), 0.0, 0.0, 1.0, "validation_score"),
            acknowledged_conflicts=[str(x) for x in ack],
        )
        g.validate()
        return g


@dataclass
class RecognitionResult:
    """Output of a single recognition cycle with explicit lifecycle stage."""
    gesture_id: str
    gesture_name: str
    kind: GestureKind
    stage: GestureStage
    confidence: float
    timestamp_s: float
    command_id: str = ""
    executed: bool = False
    reason: str = ""
    cursor_xy: Optional[Tuple[float, float]] = None


@dataclass
class CollisionWarning:
    """Potential recognition overlap detected before saving a gesture."""
    gesture_a_id: str
    gesture_a_name: str
    gesture_b_id: str
    gesture_b_name: str
    kind: GestureKind
    similarity: float
    severity: CollisionSeverity
    recommendation: str


@dataclass
class RegisteredCommand:
    """Safe, allow-listed action available to custom gestures."""
    command_id: str
    label: str
    category: str  # "system" | "media" | "app" | "url" | "shortcut" | "vision"
    description: str
    requires_confirmation: bool = False
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CommandDispatchRecord:
    """Audit record of a simulated or authorized command dispatch."""
    timestamp_s: float
    gesture_id: str
    command_id: str
    mode: ExecutionMode
    stage: GestureStage
    authorized: bool
    executed: bool
    requires_confirmation: bool
    message: str


@dataclass
class GestureProfile:
    """Versioned collection of gesture definitions and engine preferences."""
    profile_id: str
    name: str
    description: str = ""
    schema_version: str = "2.0"
    open_palm_activation_enabled: bool = True
    open_palm_dwell_ms: int = 800
    safe_park_enabled: bool = True
    gestures: Dict[str, GestureDefinition] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "profile_id": self.profile_id,
            "name": self.name,
            "description": self.description,
            "open_palm_activation_enabled": bool(self.open_palm_activation_enabled),
            "open_palm_dwell_ms": int(self.open_palm_dwell_ms),
            "safe_park_enabled": bool(self.safe_park_enabled),
            "gestures": {gid: g.to_dict() for gid, g in self.gestures.items()},
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GestureProfile":
        if not isinstance(data, dict):
            raise ValueError("Profile root must be a JSON object.")
        if "profile_id" not in data:
            raise ValueError("Missing required field: 'profile_id'.")
        pid = validate_safe_id(data["profile_id"], "profile_id")
        version = str(data.get("schema_version", ""))
        if not version.startswith("2."):
            raise ValueError(f"Unsupported gesture profile schema_version: {version!r}")
        raw_gestures = data.get("gestures")
        if raw_gestures is None:
            raw_gestures = {}
        if not isinstance(raw_gestures, dict):
            raise ValueError("Profile 'gestures' field must be an object.")
        gestures: Dict[str, GestureDefinition] = {}
        for gid, gdata in raw_gestures.items():
            if not isinstance(gdata, dict):
                raise ValueError(f"Gesture entry {gid!r} must be an object.")
            key_id = validate_safe_id(str(gid), "gesture key")
            gdata = dict(gdata)
            embedded_id = gdata.get("gesture_id")
            if embedded_id is not None and str(embedded_id) != key_id:
                raise ValueError(f"Gesture key {key_id!r} mismatches gesture_id {embedded_id!r}.")
            gdata["gesture_id"] = key_id
            gestures[key_id] = GestureDefinition.from_dict(gdata)
        return cls(
            profile_id=pid,
            name=str(data.get("name", pid)),
            description=str(data.get("description", "")),
            schema_version=version,
            open_palm_activation_enabled=bool(data.get("open_palm_activation_enabled", True)),
            open_palm_dwell_ms=_finite_int(data.get("open_palm_dwell_ms", 800), 800, 300, 3000, "open_palm_dwell_ms"),
            safe_park_enabled=bool(data.get("safe_park_enabled", True)),
            gestures=gestures,
        )
