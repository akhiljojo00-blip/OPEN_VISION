"""gui/gesture_studio.py — Native PyQt6 Custom Gesture Studio (VISION AirControl 2.0).

Runs strictly on the Qt main thread using the VISION palette (gui.theme.C) and
typography (gui.style). All recognition runs in SHADOW / TRAINING / PARKED mode —
NO physical mouse or keyboard commands are executed from this panel.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.aircontrol2 import (
    AirControl2Engine,
    CollisionWarning,
    ExecutionMode,
    GestureDefinition,
    GestureKind,
    GestureStage,
    GestureTrainer,
)
from gui.style import hud_font, mono_font
from gui.theme import C


def _btn_style(border: str = C.BORDER_B, color: str = C.PRI, bg: str = C.PANEL2) -> str:
    return (
        f"QPushButton {{ background: {bg}; color: {color}; border: 1px solid {border}; "
        f"border-radius: 3px; padding: 5px 10px; }}"
        f"QPushButton:hover {{ background: {C.PRI_GHO}; border: 1px solid {C.PRI}; }}"
        f"QPushButton:disabled {{ color: {C.TEXT_DIM}; border: 1px solid {C.BORDER}; }}"
    )


def _input_style() -> str:
    return (
        f"background: {C.DARK}; color: {C.TEXT}; border: 1px solid {C.BORDER}; "
        f"border-radius: 3px; padding: 4px 6px;"
    )


class GestureStudioWidget(QWidget):
    """VISION AirControl 2.0 Custom Gesture Studio (Shadow & Training Mode)."""

    mode_changed = pyqtSignal(str)
    status_message = pyqtSignal(str)

    def __init__(
        self,
        engine: Optional[AirControl2Engine] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine or AirControl2Engine()
        self.trainer = GestureTrainer(kind=GestureKind.STATIC)
        self._selected_id: Optional[str] = None
        self._pending_warnings: list[CollisionWarning] = []

        self.setWindowTitle("VISION AirControl 2.0 — Custom Gesture Studio (SHADOW MODE)")
        self.resize(1060, 680)
        self.setStyleSheet(f"background: {C.BG}; color: {C.TEXT};")

        self._build_ui()
        self._refresh_profiles()
        self._refresh_commands()
        self._refresh_gesture_list()
        self._update_mode_badge()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # ── Header bar ───────────────────────────────────────────────────────
        header = QHBoxLayout()
        title = QLabel("AIRCONTROL 2.0  ·  CUSTOM GESTURE STUDIO")
        title.setFont(hud_font(13, QFont.Weight.Bold))
        title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        header.addWidget(title)
        header.addStretch(1)

        self._mode_badge = QLabel("SHADOW MODE — NO DESKTOP INPUT")
        self._mode_badge.setFont(mono_font(8, QFont.Weight.Bold))
        self._mode_badge.setStyleSheet(
            f"color: {C.ACC2}; background: {C.PANEL2}; border: 1px solid {C.ACC2}; "
            f"border-radius: 3px; padding: 3px 8px;"
        )
        header.addWidget(self._mode_badge)

        self._park_btn = QPushButton("EMERGENCY STOP / PARK")
        self._park_btn.setFont(hud_font(8, QFont.Weight.Bold))
        self._park_btn.setStyleSheet(_btn_style(border=C.RED, color=C.RED, bg=C.DARK))
        self._park_btn.clicked.connect(self._on_emergency_stop)
        header.addWidget(self._park_btn)
        root.addLayout(header)

        # ── Profile & mode toolbar ───────────────────────────────────────────
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        prof_lbl = QLabel("PROFILE:")
        prof_lbl.setFont(mono_font(8, QFont.Weight.Bold))
        prof_lbl.setStyleSheet(f"color: {C.TEXT_MED};")
        toolbar.addWidget(prof_lbl)

        self._profile_combo = QComboBox()
        self._profile_combo.setStyleSheet(_input_style())
        self._profile_combo.setMinimumWidth(160)
        self._profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        toolbar.addWidget(self._profile_combo)

        btn_import = QPushButton("IMPORT JSON")
        btn_import.setStyleSheet(_btn_style())
        btn_import.clicked.connect(self._on_import_profile)
        toolbar.addWidget(btn_import)

        btn_export = QPushButton("EXPORT JSON")
        btn_export.setStyleSheet(_btn_style())
        btn_export.clicked.connect(self._on_export_profile)
        toolbar.addWidget(btn_export)

        toolbar.addStretch(1)

        self._mode_combo = QComboBox()
        self._mode_combo.setStyleSheet(_input_style())
        self._mode_combo.addItem("Shadow Observation", ExecutionMode.SHADOW.value)
        self._mode_combo.addItem("Training Lockout", ExecutionMode.TRAINING.value)
        self._mode_combo.addItem("Safe Parked", ExecutionMode.PARKED.value)
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        toolbar.addWidget(self._mode_combo)
        root.addLayout(toolbar)

        # ── Main 3-column splitter ───────────────────────────────────────────
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setStyleSheet(f"QSplitter::handle {{ background: {C.BORDER}; width: 2px; }}")

        # LEFT: Gesture list & CRUD buttons
        left = QFrame()
        left.setStyleSheet(f"background: {C.PANEL}; border: 1px solid {C.BORDER}; border-radius: 4px;")
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(10, 10, 10, 10)
        left_lay.setSpacing(6)

        lhdr = QLabel("REGISTERED GESTURES")
        lhdr.setFont(mono_font(8, QFont.Weight.Bold))
        lhdr.setStyleSheet(f"color: {C.PRI}; border: none;")
        left_lay.addWidget(lhdr)

        self._gesture_list = QListWidget()
        self._gesture_list.setFont(hud_font(9))
        self._gesture_list.setStyleSheet(
            f"QListWidget {{ background: {C.DARK}; color: {C.TEXT}; border: 1px solid {C.BORDER}; }}"
            f"QListWidget::item:selected {{ background: {C.PRI_GHO}; color: {C.WHITE}; }}"
        )
        self._gesture_list.currentItemChanged.connect(self._on_gesture_selected)
        left_lay.addWidget(self._gesture_list, 1)

        crud1 = QHBoxLayout()
        b_new = QPushButton("+ NEW")
        b_new.setStyleSheet(_btn_style(border=C.GREEN_D, color=C.GREEN))
        b_new.clicked.connect(self._on_new_gesture)
        b_dup = QPushButton("DUPLICATE")
        b_dup.setStyleSheet(_btn_style())
        b_dup.clicked.connect(self._on_duplicate_gesture)
        crud1.addWidget(b_new)
        crud1.addWidget(b_dup)
        left_lay.addLayout(crud1)

        crud2 = QHBoxLayout()
        b_tog = QPushButton("ENABLE / DISABLE")
        b_tog.setStyleSheet(_btn_style())
        b_tog.clicked.connect(self._on_toggle_enabled)
        b_del = QPushButton("DELETE")
        b_del.setStyleSheet(_btn_style(border=C.RED, color=C.RED))
        b_del.clicked.connect(self._on_delete_gesture)
        crud2.addWidget(b_tog)
        crud2.addWidget(b_del)
        left_lay.addLayout(crud2)
        splitter.addWidget(left)

        # CENTER: Gesture editor & conflict warning
        mid = QFrame()
        mid.setStyleSheet(f"background: {C.PANEL}; border: 1px solid {C.BORDER}; border-radius: 4px;")
        mid_lay = QVBoxLayout(mid)
        mid_lay.setContentsMargins(12, 10, 12, 10)
        mid_lay.setSpacing(8)

        mhdr = QLabel("GESTURE DEFINITION & COMMAND MAPPING")
        mhdr.setFont(mono_font(8, QFont.Weight.Bold))
        mhdr.setStyleSheet(f"color: {C.PRI}; border: none;")
        mid_lay.addWidget(mhdr)

        form = QFormLayout()
        form.setSpacing(6)
        self._name_edit = QLineEdit()
        self._name_edit.setStyleSheet(_input_style())
        self._desc_edit = QLineEdit()
        self._desc_edit.setStyleSheet(_input_style())
        self._kind_combo = QComboBox()
        self._kind_combo.setStyleSheet(_input_style())
        self._kind_combo.addItem("Static Pose", GestureKind.STATIC.value)
        self._kind_combo.addItem("Dynamic Movement", GestureKind.DYNAMIC.value)
        self._kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        self._cmd_combo = QComboBox()
        self._cmd_combo.setStyleSheet(_input_style())
        self._hint_edit = QLineEdit()
        self._hint_edit.setPlaceholderText("swipe_left, swipe_right, wave, circle_cw...")
        self._hint_edit.setStyleSheet(_input_style())

        self._sens_spin = QDoubleSpinBox()
        self._sens_spin.setRange(0.2, 2.0)
        self._sens_spin.setSingleStep(0.1)
        self._sens_spin.setValue(1.0)
        self._sens_spin.setStyleSheet(_input_style())

        self._conf_spin = QDoubleSpinBox()
        self._conf_spin.setRange(0.30, 0.99)
        self._conf_spin.setSingleStep(0.02)
        self._conf_spin.setValue(0.75)
        self._conf_spin.setStyleSheet(_input_style())

        self._hold_spin = QSpinBox()
        self._hold_spin.setRange(0, 3000)
        self._hold_spin.setSingleStep(50)
        self._hold_spin.setValue(180)
        self._hold_spin.setSuffix(" ms")
        self._hold_spin.setStyleSheet(_input_style())

        self._cool_spin = QSpinBox()
        self._cool_spin.setRange(100, 5000)
        self._cool_spin.setSingleStep(50)
        self._cool_spin.setValue(600)
        self._cool_spin.setSuffix(" ms")
        self._cool_spin.setStyleSheet(_input_style())

        self._enabled_chk = QCheckBox("Enabled in active profile")
        self._enabled_chk.setChecked(True)
        self._enabled_chk.setStyleSheet(f"color: {C.TEXT}; border: none;")

        form.addRow("Name:", self._name_edit)
        form.addRow("Description:", self._desc_edit)
        form.addRow("Type:", self._kind_combo)
        form.addRow("Action:", self._cmd_combo)
        form.addRow("Direction Hint:", self._hint_edit)
        form.addRow("Sensitivity:", self._sens_spin)
        form.addRow("Min Confidence:", self._conf_spin)
        form.addRow("Hold Duration:", self._hold_spin)
        form.addRow("Cooldown:", self._cool_spin)
        form.addRow("", self._enabled_chk)
        mid_lay.addLayout(form)

        # Conflict warning banner
        self._conflict_banner = QLabel("No recognition conflicts detected.")
        self._conflict_banner.setWordWrap(True)
        self._conflict_banner.setFont(mono_font(8))
        self._conflict_banner.setStyleSheet(
            f"color: {C.GREEN}; background: {C.DARK}; border: 1px solid {C.BORDER}; "
            f"border-radius: 3px; padding: 6px;"
        )
        mid_lay.addWidget(self._conflict_banner)

        self._ack_chk = QCheckBox("Acknowledge conflict warnings and save anyway")
        self._ack_chk.setStyleSheet(f"color: {C.ACC2}; border: none;")
        mid_lay.addWidget(self._ack_chk)

        save_row = QHBoxLayout()
        b_chk = QPushButton("CHECK CONFLICTS")
        b_chk.setStyleSheet(_btn_style())
        b_chk.clicked.connect(self._on_check_conflicts)
        b_save = QPushButton("SAVE GESTURE")
        b_save.setStyleSheet(_btn_style(border=C.PRI, color=C.WHITE, bg=C.PRI_GHO))
        b_save.clicked.connect(self._on_save_gesture)
        save_row.addWidget(b_chk)
        save_row.addWidget(b_save)
        mid_lay.addLayout(save_row)
        mid_lay.addStretch(1)
        splitter.addWidget(mid)

        # RIGHT: Sample trainer & shadow preview
        right = QFrame()
        right.setStyleSheet(f"background: {C.PANEL}; border: 1px solid {C.BORDER}; border-radius: 4px;")
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(10, 10, 10, 10)
        right_lay.setSpacing(6)

        rhdr = QLabel("TRAINING SAMPLES & SHADOW PREVIEW")
        rhdr.setFont(mono_font(8, QFont.Weight.Bold))
        rhdr.setStyleSheet(f"color: {C.PRI}; border: none;")
        right_lay.addWidget(rhdr)

        self._sample_list = QListWidget()
        self._sample_list.setFont(mono_font(8))
        self._sample_list.setMaximumHeight(150)
        self._sample_list.setStyleSheet(
            f"QListWidget {{ background: {C.DARK}; color: {C.TEXT}; border: 1px solid {C.BORDER}; }}"
        )
        right_lay.addWidget(self._sample_list)

        tr_row = QHBoxLayout()
        b_rej = QPushButton("REJECT SELECTED")
        b_rej.setStyleSheet(_btn_style(border=C.ACC, color=C.ACC))
        b_rej.clicked.connect(self._on_reject_sample)
        b_train = QPushButton("TRAIN & VALIDATE")
        b_train.setStyleSheet(_btn_style(border=C.GREEN_D, color=C.GREEN))
        b_train.clicked.connect(self._on_train)
        tr_row.addWidget(b_rej)
        tr_row.addWidget(b_train)
        right_lay.addLayout(tr_row)

        conf_lbl = QLabel("LIVE RECOGNITION CONFIDENCE (SIMULATED / SHADOW)")
        conf_lbl.setFont(mono_font(7, QFont.Weight.Bold))
        conf_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; border: none;")
        right_lay.addWidget(conf_lbl)

        self._conf_bar = QProgressBar()
        self._conf_bar.setRange(0, 100)
        self._conf_bar.setValue(0)
        self._conf_bar.setStyleSheet(
            f"QProgressBar {{ background: {C.BAR_BG}; border: 1px solid {C.BORDER}; "
            f"border-radius: 3px; text-align: center; color: {C.WHITE}; }}"
            f"QProgressBar::chunk {{ background: {C.PRI}; }}"
        )
        right_lay.addWidget(self._conf_bar)

        self._stage_label = QLabel("STAGE: NONE  ·  EXECUTED: NO")
        self._stage_label.setFont(mono_font(8, QFont.Weight.Bold))
        self._stage_label.setStyleSheet(f"color: {C.TEXT_MED}; border: none;")
        right_lay.addWidget(self._stage_label)

        log_lbl = QLabel("SHADOW EVENT LOG (NO PHYSICAL ACTIONS)")
        log_lbl.setFont(mono_font(7, QFont.Weight.Bold))
        log_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; border: none;")
        right_lay.addWidget(log_lbl)

        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFont(mono_font(8))
        self._log.setStyleSheet(
            f"QTextEdit {{ background: {C.DARK}; color: {C.TEXT_MED}; border: 1px solid {C.BORDER}; }}"
        )
        right_lay.addWidget(self._log, 1)
        splitter.addWidget(right)

        splitter.setSizes([250, 420, 360])
        root.addWidget(splitter, 1)

        # Status bar
        self._status = QLabel("Ready. Shadow observation active — physical mouse/keyboard execution disabled.")
        self._status.setFont(mono_font(8))
        self._status.setStyleSheet(f"color: {C.TEXT_DIM};")
        root.addWidget(self._status)

    # ── Helpers ──────────────────────────────────────────────────────────────
    def _append_log(self, text: str) -> None:
        self._log.append(text)
        self._status.setText(text)
        self.status_message.emit(text)

    def _update_mode_badge(self) -> None:
        mode = self.engine.safety.mode
        if self.engine.safety.is_emergency_stopped:
            self._mode_badge.setText("EMERGENCY STOPPED / PARKED")
            color = C.RED
        elif mode == ExecutionMode.TRAINING:
            self._mode_badge.setText("TRAINING MODE — DISPATCH LOCKED")
            color = C.ACC
        elif mode == ExecutionMode.PARKED:
            self._mode_badge.setText("SAFE PARKED")
            color = C.TEXT_MED
        else:
            self._mode_badge.setText("SHADOW MODE — NO DESKTOP INPUT")
            color = C.ACC2
        self._mode_badge.setStyleSheet(
            f"color: {color}; background: {C.PANEL2}; border: 1px solid {color}; "
            f"border-radius: 3px; padding: 3px 8px;"
        )
        self.mode_changed.emit(mode.value)

    def _refresh_profiles(self) -> None:
        self._profile_combo.blockSignals(True)
        self._profile_combo.clear()
        for p in self.engine.profile_manager.list_profiles():
            self._profile_combo.addItem(p.name, p.profile_id)
        idx = self._profile_combo.findData(self.engine.profile_manager.active_profile_id)
        if idx >= 0:
            self._profile_combo.setCurrentIndex(idx)
        self._profile_combo.blockSignals(False)

    def _refresh_commands(self) -> None:
        self._cmd_combo.clear()
        for cmd in self.engine.mapper.list_commands():
            label = f"{cmd.label} [CONFIRM]" if cmd.requires_confirmation else cmd.label
            self._cmd_combo.addItem(label, cmd.command_id)

    def _refresh_gesture_list(self) -> None:
        self._gesture_list.blockSignals(True)
        self._gesture_list.clear()
        for g in self.engine.registry.list_all():
            prefix = "●" if g.enabled else "○"
            tag = "DYN" if g.kind == GestureKind.DYNAMIC else "STA"
            item = QListWidgetItem(f"{prefix} [{tag}] {g.name}")
            item.setData(Qt.ItemDataRole.UserRole, g.gesture_id)
            self._gesture_list.addItem(item)
        self._gesture_list.blockSignals(False)

    def _refresh_samples(self) -> None:
        self._sample_list.clear()
        for s in self.trainer.samples:
            state = "OK" if s.accepted else "REJ"
            note = s.quality_notes[0] if s.quality_notes else ""
            item = QListWidgetItem(f"[{state}] {s.sample_id}  q={s.quality_score:.2f}  {note}")
            item.setData(Qt.ItemDataRole.UserRole, s.sample_id)
            self._sample_list.addItem(item)

    def _build_draft_from_form(self) -> GestureDefinition:
        gid = self._selected_id or f"custom_{uuid.uuid4().hex[:8]}"
        existing = self.engine.registry.get(gid)
        kind = GestureKind(self._kind_combo.currentData())
        return GestureDefinition(
            gesture_id=gid,
            name=self._name_edit.text().strip() or "Untitled Gesture",
            description=self._desc_edit.text().strip(),
            kind=kind,
            enabled=self._enabled_chk.isChecked(),
            builtin=existing.builtin if existing else False,
            command_id=str(self._cmd_combo.currentData() or "none"),
            sensitivity=float(self._sens_spin.value()),
            min_confidence=float(self._conf_spin.value()),
            hold_duration_ms=int(self._hold_spin.value()),
            cooldown_ms=int(self._cool_spin.value()),
            direction_hint=self._hint_edit.text().strip(),
            feature_mean=existing.feature_mean if existing else None,
            feature_std=existing.feature_std if existing else None,
            trajectory_template=existing.trajectory_template if existing else None,
            sample_count=existing.sample_count if existing else 0,
            validation_score=existing.validation_score if existing else 0.0,
            acknowledged_conflicts=list(existing.acknowledged_conflicts) if existing else [],
        )

    def update_preview(self, gesture_name: str, stage: GestureStage, confidence: float, note: str = "") -> None:
        """Update the shadow preview readout (call only on Qt main thread)."""
        self._conf_bar.setValue(int(max(0.0, min(1.0, confidence)) * 100))
        self._stage_label.setText(f"STAGE: {stage.value.upper()}  ·  EXECUTED: NO")
        if note:
            self._append_log(f"[{stage.value.upper()}] {gesture_name} ({confidence:.0%}): {note}")

    # ── Slots ────────────────────────────────────────────────────────────────
    def _on_emergency_stop(self) -> None:
        self.engine.safety.trigger_emergency_stop()
        idx = self._mode_combo.findData(ExecutionMode.PARKED.value)
        if idx >= 0:
            self._mode_combo.blockSignals(True)
            self._mode_combo.setCurrentIndex(idx)
            self._mode_combo.blockSignals(False)
        self._update_mode_badge()
        self._append_log("[SAFETY] Emergency stop triggered — all inputs released, mode PARKED.")

    def _on_profile_changed(self) -> None:
        pid = self._profile_combo.currentData()
        if not pid:
            return
        self.engine.switch_profile(str(pid))
        self._selected_id = None
        self._refresh_gesture_list()
        self._append_log(f"[PROFILE] Switched to '{self.engine.profile_manager.active_profile.name}'.")

    def _on_kind_changed(self) -> None:
        data = self._kind_combo.currentData()
        if not data:
            return
        new_kind = GestureKind(data)
        if self.trainer.kind != new_kind:
            self.trainer = GestureTrainer(kind=new_kind)
            self._refresh_samples()
            self._append_log(f"[TRAIN] Trainer switched to {new_kind.value.upper()} mode.")

    def _on_mode_changed(self) -> None:
        val = self._mode_combo.currentData()
        if val:
            target = ExecutionMode(val)
            if self.engine.safety.is_emergency_stopped and target != ExecutionMode.PARKED:
                self.engine.safety.clear_emergency_stop(target_mode=target)
            else:
                self.engine.safety.set_mode(target)
            self._update_mode_badge()
            self._append_log(f"[MODE] Switched to {str(val).upper()}.")

    def _on_gesture_selected(self, item: Optional[QListWidgetItem]) -> None:
        if item is None:
            return
        gid = item.data(Qt.ItemDataRole.UserRole)
        g = self.engine.registry.get(str(gid))
        if g is None:
            return
        self._selected_id = g.gesture_id
        self._name_edit.setText(g.name)
        self._desc_edit.setText(g.description)
        self._kind_combo.setCurrentIndex(self._kind_combo.findData(g.kind.value))
        ci = self._cmd_combo.findData(g.command_id)
        if ci >= 0:
            self._cmd_combo.setCurrentIndex(ci)
        self._hint_edit.setText(g.direction_hint)
        self._sens_spin.setValue(g.sensitivity)
        self._conf_spin.setValue(g.min_confidence)
        self._hold_spin.setValue(g.hold_duration_ms)
        self._cool_spin.setValue(g.cooldown_ms)
        self._enabled_chk.setChecked(g.enabled)
        self._ack_chk.setChecked(False)
        self.trainer = GestureTrainer(kind=g.kind)
        self._refresh_samples()
        self._on_check_conflicts()

    def _on_new_gesture(self) -> None:
        self._selected_id = f"custom_{uuid.uuid4().hex[:8]}"
        self._name_edit.setText("New Custom Gesture")
        self._desc_edit.clear()
        self._hint_edit.clear()
        self._enabled_chk.setChecked(True)
        self._ack_chk.setChecked(False)
        self.trainer = GestureTrainer(kind=GestureKind(self._kind_combo.currentData()))
        self._refresh_samples()
        self._conflict_banner.setText("Draft created. Record samples or set direction hint, then save.")
        self._append_log(f"[STUDIO] New draft gesture created ({self._selected_id}).")

    def _on_duplicate_gesture(self) -> None:
        if not self._selected_id:
            return
        dup = self.engine.registry.duplicate(self._selected_id)
        if dup:
            self._refresh_gesture_list()
            self._append_log(f"[STUDIO] Duplicated as '{dup.name}' (disabled by default).")

    def _on_toggle_enabled(self) -> None:
        if not self._selected_id:
            return
        g = self.engine.registry.get(self._selected_id)
        if g:
            self.engine.registry.set_enabled(g.gesture_id, not g.enabled)
            self.engine.profile_manager.update_active_gestures(self.engine.registry.snapshot())
            self._refresh_gesture_list()
            self._append_log(f"[STUDIO] '{g.name}' enabled={not g.enabled}.")

    def _on_delete_gesture(self) -> None:
        if not self._selected_id:
            return
        g = self.engine.registry.get(self._selected_id)
        if g and self.engine.registry.delete(g.gesture_id):
            self.engine.profile_manager.update_active_gestures(self.engine.registry.snapshot())
            self._selected_id = None
            self._refresh_gesture_list()
            self._append_log(f"[STUDIO] Deleted '{g.name}'.")

    def _on_check_conflicts(self) -> None:
        draft = self._build_draft_from_form()
        warnings = self.engine.registry.check_conflicts(draft)
        self._pending_warnings = warnings
        if not warnings:
            self._conflict_banner.setText("No recognition conflicts detected.")
            self._conflict_banner.setStyleSheet(
                f"color: {C.GREEN}; background: {C.DARK}; border: 1px solid {C.BORDER}; border-radius: 3px; padding: 6px;"
            )
            return
        lines = [
            f"⚠ {w.severity.value.upper()}: '{w.gesture_b_name}' (sim={w.similarity:.2f}) — {w.recommendation}"
            for w in warnings[:3]
        ]
        self._conflict_banner.setText("\n".join(lines))
        self._conflict_banner.setStyleSheet(
            f"color: {C.ACC2}; background: {C.DARK}; border: 1px solid {C.ACC2}; border-radius: 3px; padding: 6px;"
        )

    def _on_save_gesture(self) -> None:
        draft = self._build_draft_from_form()
        ok, warnings, msg = self.engine.registry.save(draft, acknowledge_conflicts=self._ack_chk.isChecked())
        self._pending_warnings = warnings
        if not ok:
            self._on_check_conflicts()
            self._append_log(f"[CONFLICT] {msg}")
            return
        self._selected_id = draft.gesture_id
        self.engine.profile_manager.update_active_gestures(self.engine.registry.snapshot())
        self._refresh_gesture_list()
        self._append_log(f"[SAVE] {msg}")

    def _on_reject_sample(self) -> None:
        item = self._sample_list.currentItem()
        if item is None:
            return
        sid = str(item.data(Qt.ItemDataRole.UserRole))
        if self.trainer.set_sample_accepted(sid, False):
            self._refresh_samples()
            self._append_log(f"[TRAIN] Rejected sample {sid}.")

    def _on_train(self) -> None:
        draft = self._build_draft_from_form()
        summary = self.trainer.train(draft)
        if not summary.ok:
            self._append_log(f"[TRAIN] {summary.message}")
            return
        # Never bypass conflict detection silently — honor explicit acknowledgement checkbox.
        ok, warnings, msg = self.engine.registry.save(draft, acknowledge_conflicts=self._ack_chk.isChecked())
        if not ok:
            self._on_check_conflicts()
            self._append_log(f"[TRAIN] Trained (validation {summary.validation_score:.0%}), NOT saved: {msg}")
            return
        self._selected_id = draft.gesture_id
        self.engine.profile_manager.update_active_gestures(self.engine.registry.snapshot())
        self._refresh_gesture_list()
        self._append_log(f"[TRAIN] {summary.message}")

    def closeEvent(self, event) -> None:
        self.engine.shutdown()
        super().closeEvent(event)

    def _on_export_profile(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Gesture Profile", "profile.json", "JSON (*.json)")
        if not path:
            return
        try:
            out = self.engine.profile_manager.export_profile(self.engine.profile_manager.active_profile_id, Path(path))
            self._append_log(f"[EXPORT] Saved profile to {out.name}.")
        except Exception as e:
            QMessageBox.warning(self, "Export Failed", str(e))

    def _on_import_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Gesture Profile", "", "JSON (*.json)")
        if not path:
            return
        try:
            prof = self.engine.profile_manager.import_profile(Path(path), overwrite=True)
            self._refresh_profiles()
            self._append_log(f"[IMPORT] Imported profile '{prof.name}'.")
        except Exception as e:
            QMessageBox.warning(self, "Import Failed", str(e))
