"""core/aircontrol2/gesture_profile_manager.py — Versioned multi-profile storage & import/export.

Stores normalized gesture templates and settings only (no camera recordings/frames).
Enforces schema validation, file-size limits, atomic writes, and safe path boundaries.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Dict, List, Optional

from core.aircontrol2.gesture_registry import build_builtin_dynamic_gestures
from core.aircontrol2.models import GestureDefinition, GestureProfile

MAX_PROFILE_BYTES = 2 * 1024 * 1024  # 2 MB cap on imported/exported JSON profiles


def build_default_profiles() -> Dict[str, GestureProfile]:
    """Create the three built-in profiles: Default, Productivity, and Custom."""
    default_profile = GestureProfile(
        profile_id="default",
        name="Default",
        description="Balanced general-purpose gesture profile (shadow observation mode).",
        gestures=build_builtin_dynamic_gestures(),
    )
    productivity_gestures = build_builtin_dynamic_gestures()
    if "builtin_swipe_right" in productivity_gestures:
        productivity_gestures["builtin_swipe_right"].command_id = "shortcut_tab_next"
    if "builtin_swipe_left" in productivity_gestures:
        productivity_gestures["builtin_swipe_left"].command_id = "shortcut_undo"
    productivity_profile = GestureProfile(
        profile_id="productivity",
        name="Productivity",
        description="Tab switching, undo, copy/paste, and screenshot workflows.",
        gestures=productivity_gestures,
    )
    custom_profile = GestureProfile(
        profile_id="custom",
        name="Custom",
        description="Clean workspace for user-trained static and dynamic gestures.",
        gestures={},
    )
    return {
        "default": default_profile,
        "productivity": productivity_profile,
        "custom": custom_profile,
    }


class GestureProfileManager:
    """Manages versioned gesture profiles with safe atomic JSON import/export."""

    def __init__(self, storage_dir: Optional[Path] = None) -> None:
        if storage_dir is None:
            base = Path(__file__).resolve().parent.parent.parent
            storage_dir = base / "config" / "aircontrol2_profiles"
        self.storage_dir = Path(storage_dir)
        self._profiles: Dict[str, GestureProfile] = build_default_profiles()
        self._active_profile_id: str = "default"

    @property
    def active_profile_id(self) -> str:
        return self._active_profile_id

    @property
    def active_profile(self) -> GestureProfile:
        return self._profiles[self._active_profile_id]

    def list_profiles(self) -> List[GestureProfile]:
        return [copy.deepcopy(p) for p in self._profiles.values()]

    def select_profile(self, profile_id: str) -> GestureProfile:
        if profile_id not in self._profiles:
            raise KeyError(f"Unknown gesture profile: {profile_id!r}")
        self._active_profile_id = profile_id
        return self._profiles[profile_id]

    def create_profile(self, profile_id: str, name: str, description: str = "") -> GestureProfile:
        pid = "".join(c for c in profile_id.lower().strip() if c.isalnum() or c in ("_", "-"))
        if not pid:
            raise ValueError("Invalid profile_id.")
        prof = GestureProfile(profile_id=pid, name=name.strip() or pid, description=description.strip())
        self._profiles[pid] = prof
        return prof

    def update_active_gestures(self, gestures: Dict[str, GestureDefinition]) -> None:
        self._profiles[self._active_profile_id].gestures = copy.deepcopy(gestures)

    def export_profile(self, profile_id: str, target_path: Path) -> Path:
        """Atomically export a profile as versioned JSON."""
        if profile_id not in self._profiles:
            raise KeyError(f"Unknown gesture profile: {profile_id!r}")
        out = Path(target_path)
        if out.exists() and out.is_symlink():
            raise ValueError("Refusing to overwrite symbolic link.")
        if out.suffix.lower() != ".json":
            raise ValueError("Profile export path must end with .json")
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._profiles[profile_id].to_dict(), indent=2)
        if len(payload.encode("utf-8")) > MAX_PROFILE_BYTES:
            raise ValueError("Profile exceeds maximum export size (2 MB).")
        tmp = out.with_name(f"{out.name}.tmp")
        tmp.write_text(payload, encoding="utf-8")
        try:
            os.replace(tmp, out)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except Exception:
                    pass
        return out

    def import_profile(self, source_path: Path, *, overwrite: bool = False) -> GestureProfile:
        """Safely validate and import a versioned JSON gesture profile."""
        src = Path(source_path)
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"Profile file not found: {src}")
        if src.is_symlink():
            raise ValueError("Refusing to import symbolic link.")
        if src.stat().st_size > MAX_PROFILE_BYTES:
            raise ValueError("Profile file exceeds maximum size (2 MB).")
        data = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Profile JSON root must be an object.")
        profile = GestureProfile.from_dict(data)
        if profile.profile_id in self._profiles and not overwrite:
            raise ValueError(f"Profile '{profile.profile_id}' already exists (set overwrite=True to replace).")
        self._profiles[profile.profile_id] = profile
        return copy.deepcopy(profile)

    def save_active_to_disk(self) -> Path:
        from core.aircontrol2.models import validate_safe_id
        pid = validate_safe_id(self._active_profile_id, "profile_id")
        base = self.storage_dir.resolve()
        target = (base / f"{pid}.json").resolve()
        if not target.is_relative_to(base):
            raise ValueError(f"Refusing to save profile outside storage_dir: {target}")
        return self.export_profile(self._active_profile_id, target)

    def load_all_from_disk(self) -> int:
        self.load_errors: List[str] = []
        if not self.storage_dir.exists() or self.storage_dir.is_symlink():
            return 0
        loaded = 0
        for p in sorted(self.storage_dir.glob("*.json")):
            if p.is_symlink():
                self.load_errors.append(f"Skipped symlink: {p.name}")
                continue
            try:
                self.import_profile(p, overwrite=True)
                loaded += 1
            except Exception as exc:
                self.load_errors.append(f"{p.name}: {type(exc).__name__}: {exc}")
        return loaded
