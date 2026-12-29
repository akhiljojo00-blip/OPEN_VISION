"""core/aircontrol2/adaptive_filter.py — Adaptive One Euro Filter (1D & 2D).

PawVis-inspired velocity-adaptive smoothing with strict timestamp hygiene:
  - Rejects NaN, infinite, negative, or non-monotonic timestamps safely.
  - Adapts cutoff frequency dynamically to movement speed so stationary hands
    stay rock-steady while fast sweeps track with minimal lag.
  - Supports instant reset on tracking loss or reacquisition.
"""
from __future__ import annotations

import math
from typing import Optional, Tuple


class _LowPass:
    __slots__ = ("_y",)

    def __init__(self) -> None:
        self._y: Optional[float] = None

    def apply(self, x: float, alpha: float) -> float:
        alpha = max(0.0, min(1.0, alpha))
        if self._y is None:
            self._y = x
        else:
            self._y = alpha * x + (1.0 - alpha) * self._y
        return self._y

    @property
    def last(self) -> Optional[float]:
        return self._y

    def reset(self) -> None:
        self._y = None


class AdaptiveOneEuroFilter1D:
    """Timestamp-driven 1D One Euro Filter with malformed-input guards."""

    def __init__(
        self,
        min_cutoff: float = 0.9,
        beta: float = 0.02,
        d_cutoff: float = 1.0,
        default_freq: float = 30.0,
        stale_reset_s: float = 0.5,
    ) -> None:
        self.min_cutoff = max(0.05, float(min_cutoff))
        self.beta = max(0.0, float(beta))
        self.d_cutoff = max(0.05, float(d_cutoff))
        self._default_freq = max(1.0, float(default_freq))
        self._stale_reset_s = max(0.05, float(stale_reset_s))
        self._x = _LowPass()
        self._dx = _LowPass()
        self._last_ts: Optional[float] = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * max(1e-4, cutoff))
        return 1.0 / (1.0 + tau / max(1e-5, dt))

    def filter(self, value: float, timestamp_s: float) -> float:
        if not math.isfinite(value):
            return self._x.last if self._x.last is not None else 0.0
        if not math.isfinite(timestamp_s):
            return self._x.last if self._x.last is not None else value

        if self._last_ts is None:
            self._last_ts = timestamp_s
            return self._x.apply(value, 1.0)

        dt = timestamp_s - self._last_ts
        if dt <= 0.0:
            # Non-monotonic or duplicate timestamp: keep previous filtered output safely
            return self._x.last if self._x.last is not None else value
        if dt > self._stale_reset_s:
            # Long pause / tracking recovery: reset state to avoid lagging jump
            self.reset()
            self._last_ts = timestamp_s
            return self._x.apply(value, 1.0)

        dt = max(1e-4, min(0.5, dt))
        self._last_ts = timestamp_s

        prev = self._x.last if self._x.last is not None else value
        dx = (value - prev) / dt
        edx = self._dx.apply(dx, self._alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self._x.apply(value, self._alpha(cutoff, dt))

    def reset(self) -> None:
        self._x.reset()
        self._dx.reset()
        self._last_ts = None


class AdaptiveOneEuroFilter2D:
    """2D cursor smoother with adaptive speed-coupled cutoff and deadzone."""

    def __init__(
        self,
        min_cutoff: float = 0.9,
        beta: float = 0.02,
        d_cutoff: float = 1.0,
        deadzone: float = 0.002,
    ) -> None:
        self._fx = AdaptiveOneEuroFilter1D(min_cutoff=min_cutoff, beta=beta, d_cutoff=d_cutoff)
        self._fy = AdaptiveOneEuroFilter1D(min_cutoff=min_cutoff, beta=beta, d_cutoff=d_cutoff)
        self.deadzone = max(0.0, float(deadzone))
        self._last_out: Optional[Tuple[float, float]] = None

    def filter(self, x: float, y: float, timestamp_s: float) -> Tuple[float, float]:
        sx = self._fx.filter(x, timestamp_s)
        sy = self._fy.filter(y, timestamp_s)
        if self._last_out is not None and self.deadzone > 0.0:
            dist = math.hypot(sx - self._last_out[0], sy - self._last_out[1])
            if dist < self.deadzone:
                return self._last_out
        self._last_out = (sx, sy)
        return self._last_out

    def reset(self) -> None:
        self._fx.reset()
        self._fy.reset()
        self._last_out = None
