"""core/aircontrol2/gesture_command_mapper.py — Decoupled Gesture -> Command -> Action layer.

Strictly separates gesture detection from execution:
  Gesture ID -> Registered Command -> Authorization Check -> (Shadow Simulation or Approved Dispatch)

Security invariants:
  - NO arbitrary Python execution.
  - NO arbitrary shell / subprocess commands.
  - URLs validated strictly to http/https schemes.
  - Sensitive actions carry `requires_confirmation=True`.
  - In SHADOW and TRAINING modes, commands are NEVER executed physically (`executed=False`).
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional
from urllib.parse import urlparse

from core.aircontrol2.models import (
    CommandDispatchRecord,
    ExecutionMode,
    GestureStage,
    RecognitionResult,
    RegisteredCommand,
    validate_safe_id,
)


def default_command_catalog() -> Dict[str, RegisteredCommand]:
    """Allow-listed catalog of safe commands assignable in Gesture Studio."""
    cmds = [
        RegisteredCommand("none", "No Action (Observe Only)", "system", "Record gesture without triggering any command."),
        RegisteredCommand("screenshot", "Take Screenshot", "system", "Capture the primary screen via VISION screenshot action."),
        RegisteredCommand("open_browser", "Open Default Browser", "app", "Launch the system's default web browser."),
        RegisteredCommand("open_notepad", "Open Notepad", "app", "Launch Windows Notepad."),
        RegisteredCommand("media_play_pause", "Media Play / Pause", "media", "Toggle media playback."),
        RegisteredCommand("media_next", "Media Next Track", "media", "Skip to next track."),
        RegisteredCommand("media_prev", "Media Previous Track", "media", "Return to previous track."),
        RegisteredCommand("volume_up", "Volume Up", "media", "Increase system volume by one step."),
        RegisteredCommand("volume_down", "Volume Down", "media", "Decrease system volume by one step."),
        RegisteredCommand("volume_mute", "Mute / Unmute", "media", "Toggle system audio mute."),
        RegisteredCommand("shortcut_copy", "Copy (Ctrl+C)", "shortcut", "Approved keyboard shortcut: Ctrl+C.", payload={"keys": ["ctrl", "c"]}),
        RegisteredCommand("shortcut_paste", "Paste (Ctrl+V)", "shortcut", "Approved keyboard shortcut: Ctrl+V.", payload={"keys": ["ctrl", "v"]}),
        RegisteredCommand("shortcut_undo", "Undo (Ctrl+Z)", "shortcut", "Approved keyboard shortcut: Ctrl+Z.", payload={"keys": ["ctrl", "z"]}),
        RegisteredCommand("shortcut_tab_next", "Next Tab (Ctrl+Tab)", "shortcut", "Approved keyboard shortcut: Ctrl+Tab.", payload={"keys": ["ctrl", "tab"]}),
        RegisteredCommand("safe_park", "Safe Park AirControl", "vision", "Pause AirControl 2.0 safely and release any held inputs."),
        RegisteredCommand("vision_lock_screen", "Lock Workstation", "system", "Lock Windows session (requires confirmation).", requires_confirmation=True),
    ]
    return {c.command_id: c for c in cmds}


def is_safe_url(url: str) -> bool:
    """Only allow clean http/https URLs with non-empty host and no control chars/credentials."""
    if not isinstance(url, str):
        return False
    raw = url.strip()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\t", "\0", " ")):
        return False
    try:
        p = urlparse(raw)
        if p.scheme.lower() not in ("http", "https"):
            return False
        if not p.hostname:
            return False
        if p.username is not None or p.password is not None:
            return False
        # Accessing p.port validates numeric range 0..65535 (raises ValueError on malformed port)
        _ = p.port
        return True
    except Exception:
        return False


class GestureCommandMapper:
    """Maps recognized gesture IDs to allow-listed commands with shadow simulation."""

    def __init__(self, catalog: Optional[Dict[str, RegisteredCommand]] = None) -> None:
        self._catalog: Dict[str, RegisteredCommand] = dict(catalog or default_command_catalog())
        self._history: List[CommandDispatchRecord] = []
        self._max_history = 200
        self._confirm_callback: Optional[Callable[[RegisteredCommand], bool]] = None

    def set_confirmation_callback(self, cb: Optional[Callable[[RegisteredCommand], bool]]) -> None:
        self._confirm_callback = cb

    def list_commands(self) -> List[RegisteredCommand]:
        return list(self._catalog.values())

    def get_command(self, command_id: str) -> Optional[RegisteredCommand]:
        return self._catalog.get(command_id)

    def register_url_command(self, command_id: str, label: str, url: str) -> bool:
        """Register an approved http/https URL command. Rejects unsafe schemes and IDs."""
        if not is_safe_url(url):
            return False
        try:
            cid = validate_safe_id(command_id, "command_id")
        except ValueError:
            return False
        self._catalog[cid] = RegisteredCommand(
            command_id=cid,
            label=label,
            category="url",
            description=f"Open approved URL: {url}",
            payload={"url": url},
        )
        return True

    @property
    def history(self) -> List[CommandDispatchRecord]:
        return list(self._history)

    def clear_history(self) -> None:
        self._history.clear()

    def _record(self, rec: CommandDispatchRecord) -> CommandDispatchRecord:
        self._history.append(rec)
        if len(self._history) > self._max_history:
            self._history = self._history[-self._max_history:]
        return rec

    def authorize_and_simulate(
        self,
        result: RecognitionResult,
        mode: ExecutionMode,
        *,
        safety_allowed: bool = False,
        safety_reason: str = "",
    ) -> CommandDispatchRecord:
        """Authorize a recognition result and record simulation (never executes physically in Milestone 1)."""
        if not isinstance(mode, ExecutionMode):
            result.stage = GestureStage.SUPPRESSED
            result.executed = False
            return self._record(
                CommandDispatchRecord(
                    timestamp_s=result.timestamp_s,
                    gesture_id=result.gesture_id,
                    command_id=result.command_id,
                    mode=ExecutionMode.PARKED,
                    stage=GestureStage.SUPPRESSED,
                    authorized=False,
                    executed=False,
                    requires_confirmation=False,
                    message=f"Rejected invalid execution mode: {mode!r}",
                )
            )
        # Hard invariant at dispatch boundary: Milestone 1 never executes physically.
        result.executed = False
        if result.stage != GestureStage.ACCEPTED:
            return self._record(
                CommandDispatchRecord(
                    timestamp_s=result.timestamp_s,
                    gesture_id=result.gesture_id,
                    command_id=result.command_id,
                    mode=mode,
                    stage=result.stage,
                    authorized=False,
                    executed=False,
                    requires_confirmation=False,
                    message=result.reason or f"Stage '{result.stage.value}' not eligible for dispatch.",
                )
            )

        if mode in (ExecutionMode.TRAINING, ExecutionMode.PARKED):
            result.stage = GestureStage.SUPPRESSED
            return self._record(
                CommandDispatchRecord(
                    timestamp_s=result.timestamp_s,
                    gesture_id=result.gesture_id,
                    command_id=result.command_id,
                    mode=mode,
                    stage=GestureStage.SUPPRESSED,
                    authorized=False,
                    executed=False,
                    requires_confirmation=False,
                    message=f"Locked out in {mode.value.upper()} mode.",
                )
            )

        if not safety_allowed:
            result.stage = GestureStage.SUPPRESSED
            return self._record(
                CommandDispatchRecord(
                    timestamp_s=result.timestamp_s,
                    gesture_id=result.gesture_id,
                    command_id=result.command_id,
                    mode=mode,
                    stage=GestureStage.SUPPRESSED,
                    authorized=False,
                    executed=False,
                    requires_confirmation=False,
                    message=safety_reason or "Blocked by safety gate.",
                )
            )

        cmd = self._catalog.get(result.command_id)
        if cmd is None or cmd.command_id == "none":
            result.stage = GestureStage.ACCEPTED
            return self._record(
                CommandDispatchRecord(
                    timestamp_s=result.timestamp_s,
                    gesture_id=result.gesture_id,
                    command_id=result.command_id,
                    mode=mode,
                    stage=GestureStage.ACCEPTED,
                    authorized=False,
                    executed=False,
                    requires_confirmation=False,
                    message="No executable command mapped (observe only).",
                )
            )

        if cmd.requires_confirmation:
            approved = False
            if self._confirm_callback is not None:
                try:
                    # Fail-closed strict boolean check (mirrors core.confirm invariant)
                    approved = (self._confirm_callback(cmd) is True)
                except Exception:
                    approved = False
            if not approved:
                result.stage = GestureStage.SUPPRESSED
                return self._record(
                    CommandDispatchRecord(
                        timestamp_s=result.timestamp_s,
                        gesture_id=result.gesture_id,
                        command_id=cmd.command_id,
                        mode=mode,
                        stage=GestureStage.SUPPRESSED,
                        authorized=False,
                        executed=False,
                        requires_confirmation=True,
                        message=f"'{cmd.label}' requires explicit user confirmation.",
                    )
                )

        # Milestone 1 runs strictly in SHADOW simulation — executed is ALWAYS False
        result.stage = GestureStage.AUTHORIZED
        result.executed = False
        return self._record(
            CommandDispatchRecord(
                timestamp_s=result.timestamp_s,
                gesture_id=result.gesture_id,
                command_id=cmd.command_id,
                mode=mode,
                stage=GestureStage.AUTHORIZED,
                authorized=True,
                executed=False,
                requires_confirmation=cmd.requires_confirmation,
                message=f"[SHADOW] Authorized '{cmd.label}' (NOT executed physically).",
            )
        )
