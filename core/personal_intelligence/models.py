"""core/personal_intelligence/models.py — Normalized Personal Intelligence data models.

Source records are strictly separated from AI-generated summaries so callers
can always inspect verified raw facts without confusing them with model prose.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

DEFAULT_TIMEZONE = "Asia/Kolkata"


@dataclass(frozen=True)
class AttachmentInfo:
    """Safe attachment metadata only — attachments are NEVER auto-downloaded."""
    filename: str
    mime_type: str
    size_bytes: int = 0
    attachment_id: str = ""


@dataclass(frozen=True)
class DeadlineItem:
    """Extracted deadline retaining its exact source reference."""
    title: str
    due_text: str
    due_iso: Optional[str] = None
    source_service: str = ""      # "gmail" | "calendar" | "todoist"
    source_id: str = ""
    source_label: str = ""        # e.g. subject or event/task title
    confidence: str = "heuristic" # "explicit" | "heuristic"


@dataclass(frozen=True)
class EmailMessage:
    message_id: str
    thread_id: str
    sender: str
    subject: str
    timestamp_iso: str            # converted to Asia/Kolkata
    snippet: str
    body_text: str = ""           # sanitized plain text (never persisted in disk cache)
    labels: tuple[str, ...] = ()
    is_unread: bool = False
    is_important: bool = False
    categories: tuple[str, ...] = ()  # e.g. ("university", "project", "work")
    attachments: tuple[AttachmentInfo, ...] = ()
    extracted_deadlines: tuple[DeadlineItem, ...] = ()
    action_items: tuple[str, ...] = ()


@dataclass(frozen=True)
class EmailThread:
    thread_id: str
    subject: str
    messages: tuple[EmailMessage, ...] = ()
    participants: tuple[str, ...] = ()
    latest_timestamp_iso: str = ""
    unread_count: int = 0


@dataclass(frozen=True)
class CalendarEvent:
    event_id: str
    title: str
    start_iso: str                # Asia/Kolkata local ISO string
    end_iso: str
    is_all_day: bool = False
    location: str = ""
    description: str = ""         # sanitized plain text (untrusted external input)
    attendees: tuple[str, ...] = ()
    organizer: str = ""
    calendar_id: str = "primary"
    is_deadline: bool = False
    overlaps_with: tuple[str, ...] = ()


@dataclass(frozen=True)
class TodoProject:
    project_id: str
    name: str
    color: str = ""
    is_inbox: bool = False


@dataclass(frozen=True)
class TodoTask:
    task_id: str
    content: str
    description: str = ""         # untrusted external input
    project_id: str = ""
    project_name: str = ""
    priority: int = 1             # Todoist: 4=P1 urgent .. 1=P4 normal
    due_date: Optional[str] = None
    due_datetime_iso: Optional[str] = None  # Asia/Kolkata
    due_string: str = ""
    is_overdue: bool = False
    is_today: bool = False
    is_upcoming: bool = False
    labels: tuple[str, ...] = ()
    url: str = ""


@dataclass(frozen=True)
class ConnectionStatus:
    service: str                  # "gmail" | "calendar" | "todoist"
    connected: bool
    state: str                    # "connected" | "disconnected" | "expired" | "revoked" | "error"
    account_label: str = ""       # masked/safe display identity (never tokens!)
    last_sync_iso: str = ""
    scopes: tuple[str, ...] = ()
    error: str = ""
    read_only: bool = True


@dataclass(frozen=True)
class BriefingSection:
    service: str
    available: bool
    item_count: int
    summary_lines: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class DailyBriefing:
    generated_at_iso: str
    timezone: str
    # Source facts (deterministic — never invented)
    important_emails: tuple[EmailMessage, ...] = ()
    unread_email_count: int = 0
    academic_or_project_emails: tuple[EmailMessage, ...] = ()
    today_events: tuple[CalendarEvent, ...] = ()
    overlapping_events: tuple[tuple[str, str], ...] = ()
    overdue_tasks: tuple[TodoTask, ...] = ()
    today_tasks: tuple[TodoTask, ...] = ()
    upcoming_deadlines: tuple[DeadlineItem, ...] = ()
    suggested_priorities: tuple[str, ...] = ()
    sections: tuple[BriefingSection, ...] = ()
    unavailable_services: tuple[str, ...] = ()
    # Separated AI-generated narrative (optional — empty when deterministic-only)
    ai_narrative: str = ""
    narrative_source: str = "deterministic"  # "deterministic" | "llm"


@dataclass(frozen=True)
class PrivacySettings:
    cache_ttl_s: int = 300
    max_cache_items: int = 100
    persist_metadata_cache: bool = False
    allow_llm_summarization: bool = True
    max_llm_items: int = 8
    max_llm_chars: int = 6000
    timezone: str = DEFAULT_TIMEZONE
    include_email_bodies_in_memory: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "cache_ttl_s": self.cache_ttl_s,
            "max_cache_items": self.max_cache_items,
            "persist_metadata_cache": self.persist_metadata_cache,
            "allow_llm_summarization": self.allow_llm_summarization,
            "max_llm_items": self.max_llm_items,
            "max_llm_chars": self.max_llm_chars,
            "timezone": self.timezone,
            "include_email_bodies_in_memory": self.include_email_bodies_in_memory,
        }
