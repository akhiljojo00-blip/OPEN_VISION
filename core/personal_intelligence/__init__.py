"""core/personal_intelligence — Read-only Gmail, Google Calendar, and Todoist integration.

Zero Qt imports. Zero AirControl imports. Zero automatic polling.
Zero write/send/delete/modify operations.
"""
from core.personal_intelligence.auth_manager import (
    CALENDAR_READONLY_SCOPE,
    GMAIL_READONLY_SCOPE,
    TODOIST_API_V1_BASE,
    AuthManager,
)
from core.personal_intelligence.briefing import build_daily_briefing, format_briefing_text
from core.personal_intelligence.cache import BoundedCache
from core.personal_intelligence.calendar_adapter import CalendarAdapter, detect_overlaps
from core.personal_intelligence.credential_store import CredentialStore, mask_identity, use_temp_store
from core.personal_intelligence.gmail_adapter import GmailAdapter, build_gmail_query
from core.personal_intelligence.manager import PersonalIntelligenceManager, get_manager, set_manager
from core.personal_intelligence.models import (
    DEFAULT_TIMEZONE,
    CalendarEvent,
    ConnectionStatus,
    DailyBriefing,
    DeadlineItem,
    EmailMessage,
    EmailThread,
    PrivacySettings,
    TodoProject,
    TodoTask,
)
from core.personal_intelligence.todoist_adapter import TodoistAdapter

__all__ = [
    "DEFAULT_TIMEZONE",
    "GMAIL_READONLY_SCOPE",
    "CALENDAR_READONLY_SCOPE",
    "TODOIST_API_V1_BASE",
    "AuthManager",
    "BoundedCache",
    "CalendarAdapter",
    "CalendarEvent",
    "ConnectionStatus",
    "CredentialStore",
    "DailyBriefing",
    "DeadlineItem",
    "EmailMessage",
    "EmailThread",
    "GmailAdapter",
    "PersonalIntelligenceManager",
    "PrivacySettings",
    "TodoProject",
    "TodoTask",
    "TodoistAdapter",
    "build_daily_briefing",
    "build_gmail_query",
    "detect_overlaps",
    "format_briefing_text",
    "get_manager",
    "mask_identity",
    "set_manager",
    "use_temp_store",
]
