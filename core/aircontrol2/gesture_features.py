"""core/aircontrol2/gesture_features.py — Scale- and orientation-normalized hand features.

Extracts a fixed-length deterministic feature vector (24 floats) from 21 landmarks:
  - 5 finger curl cosines (3D dot product MCP->PIP vs PIP->TIP; SO(3) invariant in world space)
  - 5 normalized tip-to-wrist distances (divided by robust multi-axis palm scale)
  - 4 thumb-tip to fingertip distances (index, middle, ring, pinky), palm-scale normalized
  - 4 adjacent fingertip spread distances (index-middle, middle-ring, ring-pinky, thumb-index MCP)
  - 5 tip-to-MCP extension ratios
  - 1 palm openness mean

Prefers metric `world_landmarks` when available for true 3D rotation invariance,
falling back cleanly to `image_landmarks`.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from core.aircontrol2.models import Landmark3D, LandmarkFrame

FEATURE_DIM = 24


def _dist(a: Landmark3D, b: Landmark3D) -> float:
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


def _cos_angle(p_from: Landmark3D, p_mid: Landmark3D, p_to: Landmark3D) -> float:
    v1x, v1y, v1z = p_mid.x - p_from.x, p_mid.y - p_from.y, p_mid.z - p_from.z
    v2x, v2y, v2z = p_to.x - p_mid.x, p_to.y - p_mid.y, p_to.z - p_mid.z
    m1 = math.sqrt(v1x * v1x + v1y * v1y + v1z * v1z)
    m2 = math.sqrt(v2x * v2x + v2y * v2y + v2z * v2z)
    if m1 * m2 < 1e-8:
        return 0.0
    c = (v1x * v2x + v1y * v2y + v1z * v2z) / (m1 * m2)
    return max(-1.0, min(1.0, c))


def palm_scale(lms: Sequence[Landmark3D], is_world: bool = False) -> float:
    """Robust multi-axis palm scale avoiding pitch-foreshortening collapse."""
    d_0_9 = _dist(lms[0], lms[9])
    d_0_5 = _dist(lms[0], lms[5])
    d_0_17 = _dist(lms[0], lms[17])
    d_5_17 = _dist(lms[5], lms[17]) * 1.25
    floor = 0.02 if is_world else 0.05
    return max(d_0_9, d_0_5, d_0_17, d_5_17, floor)


def extract_static_features(frame: LandmarkFrame) -> List[float]:
    """Extract the 24-element normalized static pose feature vector."""
    use_world = frame.world_landmarks is not None and len(frame.world_landmarks) >= 21
    lms = frame.world_landmarks if use_world else frame.image_landmarks
    scale = palm_scale(lms, is_world=use_world)

    # 1. Five finger bend cosines (mapped to [0, 1] via (cos + 1) / 2 so 1.0 = straight)
    curl_chains = (
        (1, 2, 4),    # Thumb
        (5, 6, 8),    # Index
        (9, 10, 12),  # Middle
        (13, 14, 16), # Ring
        (17, 18, 20), # Pinky
    )
    curls = [(_cos_angle(lms[a], lms[b], lms[c]) + 1.0) * 0.5 for a, b, c in curl_chains]

    # 2. Five fingertip-to-wrist distances (normalized)
    tips = (4, 8, 12, 16, 20)
    tip_wrist = [min(3.0, _dist(lms[t], lms[0]) / scale) for t in tips]

    # 3. Four thumb-tip to other fingertip distances (normalized)
    thumb_dists = [min(3.0, _dist(lms[4], lms[t]) / scale) for t in (8, 12, 16, 20)]

    # 4. Four spread distances
    spreads = [
        min(2.5, _dist(lms[8], lms[12]) / scale),
        min(2.5, _dist(lms[12], lms[16]) / scale),
        min(2.5, _dist(lms[16], lms[20]) / scale),
        min(2.5, _dist(lms[4], lms[5]) / scale),
    ]

    # 5. Five tip-to-MCP extension ratios (clamped)
    ext_chains = (
        (2, 3, 4),    # Thumb
        (5, 6, 8),    # Index
        (9, 10, 12),  # Middle
        (13, 14, 16), # Ring
        (17, 18, 20), # Pinky
    )
    ext_ratios = []
    for mcp, pip, tip in ext_chains:
        d_pip = max(1e-5, _dist(lms[pip], lms[mcp]))
        ext_ratios.append(min(3.0, _dist(lms[tip], lms[mcp]) / d_pip))

    # 6. Overall palm openness summary
    openness = sum(tip_wrist) / 5.0

    feats = curls + tip_wrist + thumb_dists + spreads + ext_ratios + [openness]
    assert len(feats) == FEATURE_DIM
    return feats


def feature_similarity(
    a: Sequence[float],
    b: Sequence[float],
    std: Optional[Sequence[float]] = None,
    orientation_tolerance: float = 0.5,
) -> float:
    """Compute normalized similarity in [0.0 .. 1.0] between two static feature vectors.

    Combines cosine similarity and Gaussian-kernelized L2 distance so both overall
    shape and absolute finger separation contribute.
    """
    if len(a) != len(b) or not a:
        return 0.0
    n = len(a)
    dot = 0.0
    na = 0.0
    nb = 0.0
    sq_err = 0.0
    tol_scale = 0.75 + 0.65 * max(0.0, min(1.0, orientation_tolerance))
    for i in range(n):
        va, vb = float(a[i]), float(b[i])
        dot += va * vb
        na += va * va
        nb += vb * vb
        sigma = max(0.18, float(std[i]) * 2.2) if (std is not None and i < len(std)) else 0.35
        diff = (va - vb) / (sigma * tol_scale)
        sq_err += diff * diff

    cos_sim = (dot / math.sqrt(na * nb)) if (na > 1e-12 and nb > 1e-12) else 0.0
    cos_sim = max(0.0, min(1.0, cos_sim))
    mean_sq = sq_err / n
    gauss_sim = math.exp(-0.5 * mean_sq)
    return max(0.0, min(1.0, 0.35 * cos_sim + 0.65 * gauss_sim))


def resample_trajectory(points: Sequence[Sequence[float]], target_len: int = 32) -> List[List[float]]:
    """Resample a variable-length 2D/3D trajectory to fixed length via linear interpolation."""
    if not points:
        return []
    dim = len(points[0])
    if len(points) == 1:
        return [[float(c) for c in points[0]] for _ in range(target_len)]

    # Compute cumulative arc length
    cum = [0.0]
    for i in range(1, len(points)):
        d = math.sqrt(sum((float(points[i][k]) - float(points[i - 1][k])) ** 2 for k in range(dim)))
        cum.append(cum[-1] + d)
    total = cum[-1]
    if total < 1e-7:
        return [[float(c) for c in points[0]] for _ in range(target_len)]

    out: List[List[float]] = []
    j = 0
    for idx in range(target_len):
        target_s = total * idx / max(1, target_len - 1)
        while j < len(cum) - 2 and cum[j + 1] < target_s:
            j += 1
        seg = cum[j + 1] - cum[j]
        t = (target_s - cum[j]) / seg if seg > 1e-9 else 0.0
        pt = [
            float(points[j][k]) + t * (float(points[j + 1][k]) - float(points[j][k]))
            for k in range(dim)
        ]
        out.append(pt)
    return out


def normalize_trajectory(points: Sequence[Sequence[float]], target_len: int = 32) -> List[List[float]]:
    """Translate to origin, scale to unit bounding radius, and resample to fixed length."""
    if len(points) < 2:
        return []
    resampled = resample_trajectory(points, target_len=target_len)
    dim = len(resampled[0])
    cx = [sum(p[k] for p in resampled) / len(resampled) for k in range(dim)]
    centered = [[p[k] - cx[k] for k in range(dim)] for p in resampled]
    max_r = max((math.sqrt(sum(v * v for v in p)) for p in centered), default=0.0)
    if max_r < 1e-6:
        return [[0.0] * dim for _ in range(target_len)]
    return [[v / max_r for v in p] for p in centered]


def trajectory_similarity(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> float:
    """Compute similarity in [0.0 .. 1.0] between two normalized trajectories."""
    if not a or not b or len(a) != len(b):
        return 0.0
    n = len(a)
    dim = min(len(a[0]), len(b[0]))
    if dim == 0:
        return 0.0
    dists = [
        math.sqrt(sum((float(a[i][k]) - float(b[i][k])) ** 2 for k in range(dim)))
        for i in range(n)
    ]
    mean_d = sum(dists) / n
    # Exponential decay: 0 mean dist -> 1.0, ~0.75 mean dist -> ~0.47
    return max(0.0, min(1.0, math.exp(-1.15 * mean_d)))


def classify_trajectory_direction(points: Sequence[Sequence[float]]) -> str:
    """Infer coarse motion pattern (swipe_*, circle_cw, circle_ccw, wave, or stationary)."""
    if len(points) < 4:
        return "stationary"
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    dx_total = xs[-1] - xs[0]
    dy_total = ys[-1] - ys[0]
    span_x = max(xs) - min(xs)
    span_y = max(ys) - min(ys)
    path_len = sum(math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]) for i in range(1, len(points)))
    if path_len < 0.04:
        return "stationary"

    # Count horizontal sign reversals for wave detection
    reversals = 0
    last_dir = 0
    for i in range(1, len(xs)):
        step = xs[i] - xs[i - 1]
        if abs(step) < 0.004:
            continue
        cur_dir = 1 if step > 0 else -1
        if last_dir and cur_dir != last_dir:
            reversals += 1
        last_dir = cur_dir
    if reversals >= 2 and span_x > 0.08 and span_x >= span_y * 0.9:
        return "wave"

    # Check circular closure via signed area (shoelace formula)
    closure = math.hypot(dx_total, dy_total)
    if path_len > 0.18 and closure < path_len * 0.45 and min(span_x, span_y) > 0.05:
        area = 0.0
        for i in range(len(points)):
            j = (i + 1) % len(points)
            area += xs[i] * ys[j] - xs[j] * ys[i]
        # In image space (y down), positive shoelace area corresponds to clockwise motion
        return "circle_cw" if area > 0 else "circle_ccw"

    # Dominant directional swipe (only when path is reasonably straight, not a partial circle/wave)
    straightness = closure / max(1e-6, path_len)
    if straightness < 0.85:
        return "stationary"
    if abs(dx_total) >= abs(dy_total):
        return "swipe_right" if dx_total > 0 else "swipe_left"
    return "swipe_down" if dy_total > 0 else "swipe_up"
