"""core/aircontrol2/gesture_safety.py — Safety coordinator, InputArbitrator & emergency stop.

Preserves VISION safety architecture:
  - Integrates with `core.input_arbitrator` (`OWNER_AIRCONTROL`).
  - Registers emergency-stop hook without overriding ULTRON preemption priority.
  - Guarantees mouse-button & keyboard-modifier release via an injectable release callback
    (zero real OS clicks required in shadow/test mode).
  - Supports configurable open-palm activation and safe parking.
"""
from __future__ import annotations

import threading
from typing import Callable, List, Optional, Tuple

from core import input_arbitrator
from core.aircontrol2.models import ExecutionMode


class GestureSafetyController:
    """Enforces mode locks, emergency stop, tracking-loss release, and safe parking."""

    def __init__(
        self,
        *,
        hook_name: str = input_arbitrator.OWNER_AIRCONTROL,
        release_mouse_cb: Optional[Callable[[], None]] = None,
        release_modifiers_cb: Optional[Callable[[], None]] = None,
        open_palm_activation_enabled: bool = True,
        safe_park_enabled: bool = True,
    ) -> None:
        self._lock = threading.RLock()
        self._hook_name = hook_name
        self._mode: ExecutionMode = ExecutionMode.SHADOW
        self._emergency_stopped: bool = False
        self._release_mouse_cb = release_mouse_cb
        self._release_modifiers_cb = release_modifiers_cb
        self.open_palm_activation_enabled = bool(open_palm_activation_enabled)
        self.safe_park_enabled = bool(safe_park_enabled)
        self._held_buttons: List[str] = []
        self._held_modifiers: List[str] = []
        self._release_events: int = 0
        self._release_errors: int = 0
        self._registered = False

    def register_hooks(self) -> None:
        if self._registered:
            return
        input_arbitrator.register_yield_callback(self._hook_name, self._on_preempted)
        input_arbitrator.register_stop_hook(self._hook_name, self.trigger_emergency_stop)
        self._registered = True

    def unregister_hooks(self) -> None:
        if not self._registered:
            return
        input_arbitrator.unregister_yield_callback(self._hook_name)
        input_arbitrator.unregister_stop_hook(self._hook_name)
        self._registered = False

    @property
    def mode(self) -> ExecutionMode:
        with self._lock:
            return self._mode

    @property
    def is_emergency_stopped(self) -> bool:
        with self._lock:
            return self._emergency_stopped

    @property
    def release_events(self) -> int:
        with self._lock:
            return self._release_events

    @property
    def release_errors(self) -> int:
        with self._lock:
            return self._release_errors

    def set_mode(self, mode: ExecutionMode) -> None:
        with self._lock:
            if not isinstance(mode, ExecutionMode):
                raise ValueError(f"Invalid ExecutionMode: {mode!r}")
            # Emergency stop CANNOT be silently cleared by set_mode(); use clear_emergency_stop().
            if self._emergency_stopped and mode != ExecutionMode.PARKED:
                return
            if mode in (ExecutionMode.TRAINING, ExecutionMode.PARKED):
                self._clear_held_and_release_locked()
            self._mode = mode

    def _clear_held_and_release_locked(self) -> None:
        self._held_buttons.clear()
        self._held_modifiers.clear()
        self._release_events += 1
        if self._release_mouse_cb is not None:
            try:
                self._release_mouse_cb()
            except Exception:
                self._release_errors += 1
        if self._release_modifiers_cb is not None:
            try:
                self._release_modifiers_cb()
            except Exception:
                self._release_errors += 1

    def track_held_button(self, button: str) -> None:
        with self._lock:
            if button not in self._held_buttons:
                self._held_buttons.append(button)

    def track_held_modifier(self, modifier: str) -> None:
        with self._lock:
            if modifier not in self._held_modifiers:
                self._held_modifiers.append(modifier)

    def release_all_inputs(self) -> None:
        """Safely release all tracked mouse buttons and keyboard modifiers."""
        with self._lock:
            self._clear_held_and_release_locked()

    def _on_preempted(self, new_owner: str) -> None:
        """Invoked when ULTRON preempts AirControl on InputArbitrator."""
        with self._lock:
            self._mode = ExecutionMode.PARKED
            self._clear_held_and_release_locked()

    def trigger_emergency_stop(self) -> None:
        """Immediate safe halt: lock stop state FIRST, then release all inputs."""
        with self._lock:
            self._emergency_stopped = True
            self._mode = ExecutionMode.PARKED
            self._clear_held_and_release_locked()

    def on_tracking_loss(self) -> None:
        """Release any held inputs immediately upon tracking loss or camera stall."""
        self.release_all_inputs()

    def clear_emergency_stop(self, target_mode: ExecutionMode = ExecutionMode.PARKED) -> bool:
        if not isinstance(target_mode, ExecutionMode):
            raise ValueError(f"Invalid ExecutionMode: {target_mode!r}")
        if target_mode != ExecutionMode.PARKED and not input_arbitrator.can_act(input_arbitrator.OWNER_AIRCONTROL):
            return False
        with self._lock:
            self._emergency_stopped = False
            self._mode = target_mode
        return True

    def can_authorize(self) -> Tuple[bool, str]:
        """Return (allowed, reason) indicating whether a command may be authorized."""
        with self._lock:
            if self._emergency_stopped:
                return False, "Emergency stop is active."
            if self._mode == ExecutionMode.TRAINING:
                return False, "Training mode active — command dispatch locked out."
            if self._mode == ExecutionMode.PARKED:
                return False, "AirControl 2.0 is safely parked."
        if not input_arbitrator.can_act(input_arbitrator.OWNER_AIRCONTROL):
            return False, f"InputArbitrator owned by '{input_arbitrator.current_owner()}'."
        return True, ""
