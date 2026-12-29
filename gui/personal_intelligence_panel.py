"""gui/personal_intelligence_panel.py — Native PyQt6 Personal Intelligence Dashboard.

Displays independent read-only connection cards (Gmail, Google Calendar, Todoist),
unified briefing, unread/important emails, today/upcoming calendar (Asia/Kolkata),
overdue/today tasks, extracted deadlines with source references, and privacy controls.

Strict rules:
  - Uses ONLY gui.theme.C hex colors and gui.style fonts (live re-theme compatible).
  - Never blocks the Qt main thread: network sync / OAuth run on background workers
    communicating strictly via pyqtSignal.
  - Never displays OAuth tokens, refresh tokens, or API tokens.
  - Never polls continuously in the background.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.personal_intelligence.briefing import format_briefing_text
from core.personal_intelligence.errors import PIError
from core.personal_intelligence.models import ConnectionStatus, DailyBriefing, PrivacySettings
from gui.style import btn_css, px_font, scroll_css
from gui.theme import C


class _ServiceCard(QFrame):
    """Independent connection card for one read-only personal service."""

    connect_requested = pyqtSignal(str)
    disconnect_requested = pyqtSignal(str)

    def __init__(self, service_id: str, title: str, scope_note: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.service_id = service_id
        self.setStyleSheet(
            f"QFrame {{ background: {C.PANEL}; border: 1px solid {C.BORDER}; border-radius: 6px; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        t = QLabel(title, self)
        t.setFont(px_font(12, QFont.Weight.DemiBold))
        t.setStyleSheet(f"color: {C.WHITE}; border: none; background: transparent;")
        hdr.addWidget(t)
        hdr.addStretch(1)

        self._badge = QLabel("Disconnected", self)
        self._badge.setFont(px_font(9, QFont.Weight.DemiBold, mono=True))
        self._badge.setStyleSheet(
            f"color: {C.TEXT_DIM}; background: {C.BAR_BG}; border: 1px solid {C.BORDER}; border-radius: 4px; padding: 2px 6px;"
        )
        hdr.addWidget(self._badge)
        lay.addLayout(hdr)

        self._meta = QLabel(scope_note, self)
        self._meta.setWordWrap(True)
        self._meta.setFont(px_font(9))
        self._meta.setStyleSheet(f"color: {C.TEXT_DIM}; border: none; background: transparent;")
        lay.addWidget(self._meta)

        self._sync_lbl = QLabel("Last sync: never", self)
        self._sync_lbl.setFont(px_font(9, mono=True))
        self._sync_lbl.setStyleSheet(f"color: {C.TEXT_MED}; border: none; background: transparent;")
        lay.addWidget(self._sync_lbl)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        self._conn_btn = QPushButton("Connect", self)
        self._conn_btn.setFixedHeight(26)
        self._conn_btn.setFont(px_font(9, QFont.Weight.DemiBold))
        self._conn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._conn_btn.setStyleSheet(btn_css("primary", align="center"))
        self._conn_btn.clicked.connect(lambda: self.connect_requested.emit(self.service_id))
        btns.addWidget(self._conn_btn)

        self._disc_btn = QPushButton("Disconnect", self)
        self._disc_btn.setFixedHeight(26)
        self._disc_btn.setFont(px_font(9, QFont.Weight.DemiBold))
        self._disc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._disc_btn.setStyleSheet(btn_css("dim", align="center"))
        self._disc_btn.clicked.connect(lambda: self.disconnect_requested.emit(self.service_id))
        self._disc_btn.setEnabled(False)
        btns.addWidget(self._disc_btn)
        lay.addLayout(btns)

    def apply_status(self, st: ConnectionStatus) -> None:
        if st.connected:
            self._badge.setText("Connected")
            self._badge.setStyleSheet(
                f"color: {C.GREEN}; background: {C.BAR_BG}; border: 1px solid {C.GREEN_D}; border-radius: 4px; padding: 2px 6px;"
            )
            acct = st.account_label or "Authenticated (read-only)"
            self._meta.setText(f"Account: {acct}")
            self._conn_btn.setText("Reconnect")
            self._conn_btn.setStyleSheet(btn_css("dim", align="center"))
            self._disc_btn.setEnabled(True)
        elif st.state in ("expired", "revoked", "error"):
            self._badge.setText(st.state.capitalize())
            self._badge.setStyleSheet(
                f"color: {C.RED}; background: {C.BAR_BG}; border: 1px solid {C.RED}; border-radius: 4px; padding: 2px 6px;"
            )
            self._meta.setText(st.error or "Reconnect required.")
            self._conn_btn.setText("Reconnect")
            self._conn_btn.setStyleSheet(btn_css("primary", align="center"))
            self._disc_btn.setEnabled(True)
        else:
            self._badge.setText("Disconnected")
            self._badge.setStyleSheet(
                f"color: {C.TEXT_DIM}; background: {C.BAR_BG}; border: 1px solid {C.BORDER}; border-radius: 4px; padding: 2px 6px;"
            )
            self._conn_btn.setText("Connect")
            self._conn_btn.setStyleSheet(btn_css("primary", align="center"))
            self._disc_btn.setEnabled(False)
        sync_txt = st.last_sync_iso[:19].replace("T", " ") if st.last_sync_iso else "never"
        self._sync_lbl.setText(f"Last sync: {sync_txt}")


class PersonalIntelligencePanel(QWidget):
    """Docked native PyQt6 Personal Intelligence dashboard (read-only, fault-isolated)."""

    _briefing_ready = pyqtSignal(object, str)     # (DailyBriefing | None, status_msg)
    _status_ready = pyqtSignal(object, str)       # (dict[str, ConnectionStatus], msg)
    _email_summary_ready = pyqtSignal(str, str)   # (summary_text, status_msg)

    def __init__(self, parent: Optional[QWidget] = None, *, manager: Any = None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._busy = False

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"PersonalIntelligencePanel {{ background: {C.BG}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header & Controls
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t = QLabel("Personal Intelligence", self)
        t.setFont(px_font(15, QFont.Weight.DemiBold, spacing=0.4))
        t.setStyleSheet(f"color: {C.WHITE}; background: transparent;")
        sub = QLabel(
            "Read-only Gmail, Google Calendar (Asia/Kolkata), and Todoist API v1. "
            "No continuous polling; no write actions.",
            self,
        )
        sub.setFont(px_font(10))
        sub.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        title_col.addWidget(t)
        title_col.addWidget(sub)
        hdr.addLayout(title_col, 1)

        self._status_lbl = QLabel("Idle", self)
        self._status_lbl.setFont(px_font(9, mono=True))
        self._status_lbl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        hdr.addWidget(self._status_lbl)

        self._refresh_btn = QPushButton("Refresh", self)
        self._refresh_btn.setFixedHeight(28)
        self._refresh_btn.setFont(px_font(10, QFont.Weight.DemiBold))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setStyleSheet(btn_css("primary", align="center"))
        self._refresh_btn.clicked.connect(self.refresh_async)
        hdr.addWidget(self._refresh_btn)

        self._summarize_btn = QPushButton("Summarize emails", self)
        self._summarize_btn.setFixedHeight(28)
        self._summarize_btn.setFont(px_font(10))
        self._summarize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._summarize_btn.setStyleSheet(btn_css("dim", align="center"))
        self._summarize_btn.clicked.connect(self.summarize_emails_async)
        hdr.addWidget(self._summarize_btn)

        self._clear_btn = QPushButton("Clear cache", self)
        self._clear_btn.setFixedHeight(28)
        self._clear_btn.setFont(px_font(10))
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.setStyleSheet(btn_css("dim", align="center"))
        self._clear_btn.clicked.connect(self._on_clear_cache)
        hdr.addWidget(self._clear_btn)
        root.addLayout(hdr)

        # Connection Cards Row
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self._cards: dict[str, _ServiceCard] = {
            "gmail": _ServiceCard("gmail", "Gmail", "Scope: gmail.readonly (read-only)", self),
            "calendar": _ServiceCard("calendar", "Google Calendar", "Scope: calendar.readonly · Asia/Kolkata", self),
            "todoist": _ServiceCard("todoist", "Todoist", "API v1 Bearer token (read-only)", self),
        }
        for card in self._cards.values():
            card.connect_requested.connect(self._on_connect)
            card.disconnect_requested.connect(self._on_disconnect)
            cards_row.addWidget(card, 1)
        root.addLayout(cards_row)

        # Privacy Controls Strip
        priv_card = QFrame(self)
        priv_card.setStyleSheet(
            f"QFrame {{ background: {C.PANEL}; border: 1px solid {C.BORDER}; border-radius: 6px; }}"
        )
        pl = QHBoxLayout(priv_card)
        pl.setContentsMargins(12, 6, 12, 6)
        pl.setSpacing(14)

        self._llm_chk = QCheckBox("Allow bounded LLM summaries", priv_card)
        self._llm_chk.setFont(px_font(9))
        self._llm_chk.setStyleSheet(f"color: {C.TEXT_MED}; border: none; background: transparent;")
        self._llm_chk.setChecked(True)
        self._llm_chk.toggled.connect(self._save_privacy)
        pl.addWidget(self._llm_chk)

        ttl_lbl = QLabel("Cache TTL (s):", priv_card)
        ttl_lbl.setFont(px_font(9))
        ttl_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; border: none; background: transparent;")
        pl.addWidget(ttl_lbl)

        self._ttl_spin = QSpinBox(priv_card)
        self._ttl_spin.setRange(30, 3600)
        self._ttl_spin.setValue(300)
        self._ttl_spin.setFixedWidth(72)
        self._ttl_spin.setStyleSheet(
            f"QSpinBox {{ background: {C.BAR_BG}; color: {C.WHITE}; border: 1px solid {C.BORDER}; padding: 2px; }}"
        )
        self._ttl_spin.valueChanged.connect(self._save_privacy)
        pl.addWidget(self._ttl_spin)

        oauth_btn = QPushButton("Load Google OAuth client JSON", priv_card)
        oauth_btn.setFixedHeight(24)
        oauth_btn.setFont(px_font(9))
        oauth_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        oauth_btn.setStyleSheet(btn_css("dim", align="center"))
        oauth_btn.clicked.connect(self._on_load_google_client)
        pl.addWidget(oauth_btn)
        pl.addStretch(1)
        root.addWidget(priv_card)

        # Scrollable Information Panels
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(
            scroll_css()
            + f" QScrollArea {{ background: {C.BAR_BG}; border: 1px solid {C.BORDER}; border-radius: 6px; }}"
        )
        content = QWidget()
        content.setStyleSheet(f"background: {C.BAR_BG};")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        self._briefing_lbl = self._add_section(cl, "Daily briefing")
        self._emails_lbl = self._add_section(cl, "Unread & important emails")
        self._calendar_lbl = self._add_section(cl, "Today's schedule (Asia/Kolkata)")
        self._tasks_lbl = self._add_section(cl, "Overdue & today's tasks")
        self._deadlines_lbl = self._add_section(cl, "Upcoming deadlines (with source)")
        cl.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        self._briefing_ready.connect(self._apply_briefing)
        self._status_ready.connect(self._apply_statuses)
        self._email_summary_ready.connect(self._apply_email_summary)
        self.reload_statuses()

    def _add_section(self, layout: QVBoxLayout, title: str) -> QLabel:
        box = QFrame(self)
        box.setStyleSheet(
            f"QFrame {{ background: {C.PANEL}; border: 1px solid {C.BORDER}; border-radius: 6px; }}"
        )
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(4)
        h = QLabel(title, box)
        h.setFont(px_font(11, QFont.Weight.DemiBold))
        h.setStyleSheet(f"color: {C.WHITE}; border: none; background: transparent;")
        bl.addWidget(h)
        body = QLabel("Connect a service and click Refresh to load read-only data.", box)
        body.setWordWrap(True)
        body.setFont(px_font(9, mono=True))
        body.setStyleSheet(f"color: {C.TEXT_MED}; border: none; background: transparent;")
        bl.addWidget(body)
        layout.addWidget(box)
        return body

    def _get_mgr(self):
        if self._manager is not None:
            return self._manager
        from core.personal_intelligence import get_manager
        return get_manager()

    def reload_statuses(self) -> None:
        try:
            mgr = self._get_mgr()
            sts = mgr.statuses()
            self._apply_statuses(sts, "Ready")
            self._llm_chk.blockSignals(True)
            self._ttl_spin.blockSignals(True)
            self._llm_chk.setChecked(bool(mgr.privacy.allow_llm_summarization))
            self._ttl_spin.setValue(int(mgr.privacy.cache_ttl_s))
            self._llm_chk.blockSignals(False)
            self._ttl_spin.blockSignals(False)
        except Exception as exc:
            self._status_lbl.setText(f"Error: {type(exc).__name__}")

    def _apply_statuses(self, statuses: dict[str, ConnectionStatus], msg: str) -> None:
        for svc, st in (statuses or {}).items():
            if svc in self._cards:
                self._cards[svc].apply_status(st)
        self._status_lbl.setText(msg)
        self._busy = False
        self._refresh_btn.setEnabled(True)
        self._summarize_btn.setEnabled(True)

    def _apply_email_summary(self, summary_text: str, msg: str) -> None:
        self._status_lbl.setText(msg)
        self._busy = False
        self._refresh_btn.setEnabled(True)
        self._summarize_btn.setEnabled(True)
        if summary_text:
            self._emails_lbl.setText(summary_text)

    def _apply_briefing(self, briefing: Optional[DailyBriefing], msg: str) -> None:
        self._status_lbl.setText(msg)
        self._busy = False
        self._refresh_btn.setEnabled(True)
        self._summarize_btn.setEnabled(True)
        if briefing is None:
            return
        self._briefing_lbl.setText(format_briefing_text(briefing))

        if "gmail" in briefing.unavailable_services:
            self._emails_lbl.setText("Gmail is disconnected or unavailable.")
        elif not briefing.important_emails and briefing.unread_email_count == 0:
            self._emails_lbl.setText("No unread emails.")
        else:
            lines = [f"{briefing.unread_email_count} unread, {len(briefing.important_emails)} important."]
            for e in briefing.important_emails[:6]:
                cats = f" [{', '.join(e.categories)}]" if e.categories else ""
                lines.append(f"- {e.subject} — {e.sender}{cats}")
            self._emails_lbl.setText("\n".join(lines))

        if "calendar" in briefing.unavailable_services:
            self._calendar_lbl.setText("Google Calendar is disconnected or unavailable.")
        elif not briefing.today_events:
            self._calendar_lbl.setText("No events scheduled today.")
        else:
            lines = []
            for ev in briefing.today_events[:8]:
                ov = " [OVERLAP]" if ev.overlaps_with else ""
                lines.append(f"- {ev.start_iso} · {ev.title}{ov}")
            self._calendar_lbl.setText("\n".join(lines))

        if "todoist" in briefing.unavailable_services:
            self._tasks_lbl.setText("Todoist is disconnected or unavailable.")
        elif not briefing.overdue_tasks and not briefing.today_tasks:
            self._tasks_lbl.setText("No overdue or today tasks.")
        else:
            lines = []
            for t in (list(briefing.overdue_tasks) + list(briefing.today_tasks))[:10]:
                flag = "[OVERDUE]" if t.is_overdue else "[TODAY]"
                lines.append(f"- [P{5 - t.priority}] {t.content} {flag}")
            self._tasks_lbl.setText("\n".join(lines))

        if not briefing.upcoming_deadlines:
            self._deadlines_lbl.setText("No deadlines extracted yet.")
        else:
            self._deadlines_lbl.setText("\n".join(
                f"- {d.title} · {d.due_text} (source: {d.source_service}: {d.source_label})"
                for d in briefing.upcoming_deadlines[:8]
            ))

    def summarize_emails_async(self) -> None:
        if self._busy:
            return
        self._busy = True
        self._refresh_btn.setEnabled(False)
        self._summarize_btn.setEnabled(False)
        self._status_lbl.setText("Summarizing emails...")

        def _work() -> None:
            try:
                mgr = self._get_mgr()
                want_llm = bool(mgr.privacy.allow_llm_summarization)
                text, meta = mgr.answer_query_result("Summarize my latest emails.", use_llm=want_llm, mode="jarvis")
                src = str(meta.get("source") or "deterministic")
                llm_st = str(meta.get("llm_status") or "")
                status = f"Summary ({src})" if not llm_st or llm_st == "ok" else f"Summary ({src}: {llm_st})"
                self._email_summary_ready.emit(text, status)
            except Exception as exc:
                self._email_summary_ready.emit(f"Email summarization failed: {type(exc).__name__}", f"Error: {type(exc).__name__}")

        threading.Thread(target=_work, daemon=True, name="pi-summarize").start()

    def refresh_async(self) -> None:
        if self._busy:
            return
        self._busy = True
        self._refresh_btn.setEnabled(False)
        self._summarize_btn.setEnabled(False)
        self._status_lbl.setText("Loading...")

        def _work() -> None:
            try:
                mgr = self._get_mgr()
                b = mgr.get_daily_briefing(force_refresh=True, use_llm=False)
                sts = mgr.statuses()
                self._status_ready.emit(sts, "Updated")
                self._briefing_ready.emit(b, "Updated")
            except Exception as exc:
                self._briefing_ready.emit(None, f"Error: {type(exc).__name__}")

        threading.Thread(target=_work, daemon=True, name="pi-refresh").start()

    def _on_clear_cache(self) -> None:
        try:
            n = self._get_mgr().clear_cache()
            self._status_lbl.setText(f"Cleared {n} cached item(s)")
        except Exception as exc:
            self._status_lbl.setText(f"Cache clear failed: {type(exc).__name__}")

    def _save_privacy(self) -> None:
        try:
            mgr = self._get_mgr()
            cur = mgr.privacy
            mgr.update_privacy(PrivacySettings(
                cache_ttl_s=int(self._ttl_spin.value()),
                max_cache_items=cur.max_cache_items,
                persist_metadata_cache=cur.persist_metadata_cache,
                allow_llm_summarization=bool(self._llm_chk.isChecked()),
                max_llm_items=cur.max_llm_items,
                max_llm_chars=cur.max_llm_chars,
                timezone=cur.timezone,
                include_email_bodies_in_memory=cur.include_email_bodies_in_memory,
            ))
        except Exception:
            pass

    def _on_load_google_client(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Select Google Desktop OAuth Client JSON", "", "JSON Files (*.json)"
        )
        if not path_str:
            return
        try:
            raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
            self._get_mgr().auth.configure_google_oauth_client(raw)
            self._status_lbl.setText("Google OAuth client saved (DPAPI encrypted)")
        except Exception as exc:
            self._status_lbl.setText(f"Invalid OAuth JSON: {type(exc).__name__}")

    def _on_connect(self, service: str) -> None:
        if service == "todoist":
            tok, ok = QInputDialog.getText(
                self,
                "Connect Todoist (Read-Only)",
                "Enter your Todoist API v1 token (stored encrypted via DPAPI, never logged):",
                QLineEdit.EchoMode.Password,
            )
            if not ok or not tok.strip():
                return
            self._status_lbl.setText("Validating Todoist token...")

            def _work() -> None:
                try:
                    mgr = self._get_mgr()
                    mgr.auth.connect_todoist(tok.strip())
                    self._status_ready.emit(mgr.statuses(), "Todoist connected")
                except PIError as exc:
                    self._status_ready.emit(self._get_mgr().statuses(), str(exc)[:80])
                except Exception as exc:
                    self._status_ready.emit(self._get_mgr().statuses(), f"Error: {type(exc).__name__}")

            threading.Thread(target=_work, daemon=True, name="pi-connect-todoist").start()
            return

        # Google OAuth 2.0 loopback browser flow (off Qt thread).
        self._status_lbl.setText(f"Authorizing {service} in browser...")

        def _work_google() -> None:
            try:
                mgr = self._get_mgr()
                mgr.auth.connect_google(service, open_browser=True)
                self._status_ready.emit(mgr.statuses(), f"{service} connected")
            except PIError as exc:
                self._status_ready.emit(self._get_mgr().statuses(), str(exc)[:80])
            except Exception as exc:
                self._status_ready.emit(self._get_mgr().statuses(), f"Error: {type(exc).__name__}")

        threading.Thread(target=_work_google, daemon=True, name=f"pi-connect-{service}").start()

    def _on_disconnect(self, service: str) -> None:
        self._status_lbl.setText(f"Disconnecting {service}...")

        def _work() -> None:
            try:
                mgr = self._get_mgr()
                mgr.disconnect(service, revoke=True)
                self._status_ready.emit(mgr.statuses(), f"{service} disconnected")
            except Exception as exc:
                self._status_ready.emit(self._get_mgr().statuses(), f"Error: {type(exc).__name__}")

        threading.Thread(target=_work, daemon=True, name=f"pi-disconnect-{service}").start()
