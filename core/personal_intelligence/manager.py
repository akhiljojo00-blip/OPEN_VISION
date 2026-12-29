"""core/personal_intelligence/manager.py — Shared Personal Intelligence coordinator.

Coordinates Gmail, Google Calendar, and Todoist independently:
  - One service failing NEVER disables the others.
  - Bounded TTL caching avoids redundant API calls (no continuous auto-polling).
  - Strictly read-only; no external write operations.
  - Untrusted content helper for ULTRON planning wraps everything via safety.wrap_untrusted().
  - Zero Qt imports. Zero AirControl imports.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, Optional

import httpx

from core.personal_intelligence.auth_manager import AuthManager
from core.personal_intelligence.briefing import build_daily_briefing, format_briefing_text
from core.personal_intelligence.cache import BoundedCache
from core.personal_intelligence.calendar_adapter import CalendarAdapter
from core.personal_intelligence.credential_store import CredentialStore
from core.personal_intelligence.errors import PIError
from core.personal_intelligence.gmail_adapter import GmailAdapter
from core.personal_intelligence.models import (
    DEFAULT_TIMEZONE,
    CalendarEvent,
    ConnectionStatus,
    DailyBriefing,
    DeadlineItem,
    EmailMessage,
    PrivacySettings,
    TodoTask,
)
from core.personal_intelligence.normalizer import wrap_untrusted_content
from core.personal_intelligence.summarizer import (
    deterministic_calendar_summary,
    deterministic_email_summary,
    deterministic_tasks_summary,
    filter_emails_needing_response,
    summarize_emails_detailed,
)
from core.personal_intelligence.todoist_adapter import TodoistAdapter


class PersonalIntelligenceManager:
    """Thread-safe coordinator over isolated read-only Gmail, Calendar, and Todoist adapters."""

    def __init__(
        self,
        *,
        store: Optional[CredentialStore] = None,
        auth: Optional[AuthManager] = None,
        cache: Optional[BoundedCache] = None,
        transport: Optional[httpx.BaseTransport] = None,
        timezone: str = DEFAULT_TIMEZONE,
    ) -> None:
        self.store = store or CredentialStore()
        self.auth = auth or AuthManager(self.store, transport=transport)
        self.privacy = self._load_privacy(timezone)
        self.cache = cache or BoundedCache(
            ttl_s=self.privacy.cache_ttl_s,
            max_items=self.privacy.max_cache_items,
        )
        self.gmail = GmailAdapter(self.auth, transport=transport, timezone=self.privacy.timezone)
        self.calendar = CalendarAdapter(self.auth, transport=transport, timezone=self.privacy.timezone)
        self.todoist = TodoistAdapter(self.auth, transport=transport, timezone=self.privacy.timezone)
        self._lock = threading.RLock()

    def _load_privacy(self, fallback_tz: str) -> PrivacySettings:
        raw = self.store.load_privacy_settings()
        if not raw:
            return PrivacySettings(timezone=fallback_tz or DEFAULT_TIMEZONE)
        return PrivacySettings(
            cache_ttl_s=max(10, int(raw.get("cache_ttl_s", 300))),
            max_cache_items=max(10, int(raw.get("max_cache_items", 100))),
            persist_metadata_cache=bool(raw.get("persist_metadata_cache", False)),
            allow_llm_summarization=bool(raw.get("allow_llm_summarization", True)),
            max_llm_items=max(1, min(20, int(raw.get("max_llm_items", 8)))),
            max_llm_chars=max(500, min(16000, int(raw.get("max_llm_chars", 6000)))),
            timezone=str(raw.get("timezone") or fallback_tz or DEFAULT_TIMEZONE),
            include_email_bodies_in_memory=bool(raw.get("include_email_bodies_in_memory", True)),
        )

    def update_privacy(self, settings: PrivacySettings) -> None:
        with self._lock:
            self.privacy = settings
            self.cache.configure(ttl_s=settings.cache_ttl_s, max_items=settings.max_cache_items)
            self.store.save_privacy_settings(settings.to_dict())

    def statuses(self) -> dict[str, ConnectionStatus]:
        return {
            "gmail": self.gmail.status(),
            "calendar": self.calendar.status(),
            "todoist": self.todoist.status(),
        }

    def disconnect(self, service: str, *, revoke: bool = True) -> bool:
        self.cache.clear(service)
        return self.auth.disconnect(service, revoke=revoke)

    def clear_cache(self, service: Optional[str] = None) -> int:
        return self.cache.clear(service)

    # ── Cached read-only retrieval helpers ───────────────────────────────────
    def get_unread_emails(self, *, max_results: int = 15, force_refresh: bool = False) -> list[EmailMessage]:
        ck = f"unread:{max_results}"
        if not force_refresh:
            hit = self.cache.get("gmail", ck)
            if hit is not None:
                return hit
        msgs = self.gmail.fetch_unread(
            max_results=max_results,
            include_body=self.privacy.include_email_bodies_in_memory,
        )
        self.cache.set("gmail", ck, msgs)
        return msgs

    def get_recent_emails(self, *, max_results: int = 15, force_refresh: bool = False) -> list[EmailMessage]:
        """Fetch latest inbox messages (read and unread), strictly read-only."""
        ck = f"recent:{max_results}"
        if not force_refresh:
            hit = self.cache.get("gmail", ck)
            if hit is not None:
                return hit
        msgs = self.gmail.fetch_messages(
            unread_only=False,
            max_results=max_results,
            include_body=self.privacy.include_email_bodies_in_memory,
        )
        self.cache.set("gmail", ck, msgs)
        return msgs

    def search_emails(
        self,
        *,
        sender: str = "",
        subject: str = "",
        keywords: str = "",
        unread_only: bool = False,
        max_results: int = 15,
    ) -> list[EmailMessage]:
        return self.gmail.fetch_messages(
            unread_only=unread_only,
            sender=sender,
            subject=subject,
            keywords=keywords,
            max_results=max_results,
            include_body=self.privacy.include_email_bodies_in_memory,
        )

    def get_today_events(self, *, force_refresh: bool = False) -> list[CalendarEvent]:
        if not force_refresh:
            hit = self.cache.get("calendar", "today")
            if hit is not None:
                return hit
        evs = self.calendar.get_today_events()
        self.cache.set("calendar", "today", evs)
        return evs

    def get_tomorrow_events(self, *, force_refresh: bool = False) -> list[CalendarEvent]:
        if not force_refresh:
            hit = self.cache.get("calendar", "tomorrow")
            if hit is not None:
                return hit
        evs = self.calendar.get_tomorrow_events()
        self.cache.set("calendar", "tomorrow", evs)
        return evs

    def get_week_events(self, *, force_refresh: bool = False) -> list[CalendarEvent]:
        if not force_refresh:
            hit = self.cache.get("calendar", "week")
            if hit is not None:
                return hit
        evs = self.calendar.get_week_events()
        self.cache.set("calendar", "week", evs)
        return evs

    def get_active_tasks(self, *, force_refresh: bool = False) -> list[TodoTask]:
        if not force_refresh:
            hit = self.cache.get("todoist", "active")
            if hit is not None:
                return hit
        tasks = self.todoist.get_active_tasks()
        self.cache.set("todoist", "active", tasks)
        return tasks

    def get_daily_briefing(
        self,
        *,
        force_refresh: bool = False,
        use_llm: bool = False,
        mode: str = "jarvis",
        llm_fn: Optional[Callable[[str], str]] = None,
    ) -> DailyBriefing:
        """Fault-isolated briefing: one disconnected/failing service never blocks the others."""
        emails: Optional[list[EmailMessage]] = None
        events: Optional[list[CalendarEvent]] = None
        tasks: Optional[list[TodoTask]] = None
        unavailable: dict[str, str] = {}

        try:
            emails = self.get_unread_emails(max_results=15, force_refresh=force_refresh)
        except PIError as exc:
            unavailable["gmail"] = str(exc)
        except Exception as exc:
            unavailable["gmail"] = f"unexpected error ({type(exc).__name__})"

        try:
            events = self.get_today_events(force_refresh=force_refresh)
        except PIError as exc:
            unavailable["calendar"] = str(exc)
        except Exception as exc:
            unavailable["calendar"] = f"unexpected error ({type(exc).__name__})"

        try:
            tasks = self.get_active_tasks(force_refresh=force_refresh)
        except PIError as exc:
            unavailable["todoist"] = str(exc)
        except Exception as exc:
            unavailable["todoist"] = f"unexpected error ({type(exc).__name__})"

        return build_daily_briefing(
            emails=emails,
            events=events,
            tasks=tasks,
            unavailable=unavailable,
            timezone=self.privacy.timezone,
            privacy=self.privacy,
            use_llm_narrative=use_llm,
            mode=mode,
            llm_fn=llm_fn,
        )

    def get_untrusted_context_for_ultron(self, goal: str = "", *, force_refresh: bool = False) -> str:
        """Build strictly untrusted-wrapped, redacted context for ULTRON task planning."""
        parts: list[str] = []
        brief = self.get_daily_briefing(force_refresh=force_refresh, use_llm=False)
        if "gmail" not in brief.unavailable_services:
            txt = deterministic_email_summary(list(brief.important_emails or ())[:5])
            parts.append(wrap_untrusted_content("gmail", txt, max_chars=1200))
        if "calendar" not in brief.unavailable_services:
            txt = deterministic_calendar_summary(list(brief.today_events)[:8], label="Today")
            parts.append(wrap_untrusted_content("calendar", txt, max_chars=1200))
        if "todoist" not in brief.unavailable_services:
            txt = deterministic_tasks_summary(list(brief.overdue_tasks + brief.today_tasks)[:8], label="Tasks")
            parts.append(wrap_untrusted_content("todoist", txt, max_chars=1200))
        if not parts:
            return "Personal Intelligence: no connected services available."
        return "\n\n".join(parts)

    def answer_query_result(
        self,
        query: str,
        *,
        use_llm: Optional[bool] = None,
        mode: str = "jarvis",
        llm_fn: Optional[Callable[[str], str]] = None,
    ) -> tuple[str, dict[str, Any]]:
        """Route natural-language personal intelligence queries deterministically first.

        Returns (text, metadata) where metadata carries service, source, count,
        llm_status, and optional error/error_type (never tokens or full bodies).
        """
        low = " ".join(str(query or "").strip().lower().split())
        auto_llm = any(
            h in low
            for h in (
                "summarize", "summarise", "summary", "analyze", "analyse",
                "respond", "reply", "action required", "need to answer",
            )
        )
        want_llm = bool(use_llm) if use_llm is not None else auto_llm

        if not low or "briefing" in low or "morning brief" in low:
            b = self.get_daily_briefing(use_llm=want_llm, mode=mode, llm_fn=llm_fn)
            return format_briefing_text(b), {
                "service": "all",
                "source": b.narrative_source,
                "count": b.unread_email_count + len(b.today_events) + len(b.overdue_tasks) + len(b.today_tasks),
                "llm_status": "ok" if b.narrative_source == "llm" else ("not_requested" if not want_llm else "fallback"),
            }

        try:
            # 1. Internship / career / opportunity search
            if any(k in low for k in ("internship", "intern ", "opportunities", "opportunity", "placement", "fellowship", "recruiter", "hiring")):
                msgs = self.search_emails(
                    keywords="internship OR intern OR opportunity OR career OR hiring OR recruiter OR fellowship OR placement",
                    max_results=15,
                )
                if not msgs:
                    recent = self.get_recent_emails(max_results=15)
                    msgs = [
                        m for m in recent
                        if "opportunities" in m.categories
                        or any(w in f"{m.subject} {m.snippet} {m.body_text}".lower() for w in ("intern", "opportunit", "career", "hiring", "fellowship", "placement"))
                    ]
                txt, src, status = summarize_emails_detailed(
                    msgs,
                    privacy=self.privacy,
                    use_llm=want_llm,
                    mode=mode,
                    llm_fn=llm_fn,
                    goal=query,
                    heading="Internship & opportunity emails",
                )
                return txt, {"service": "gmail", "source": src, "count": len(msgs), "llm_status": status}

            # 2. University / academic / assignment / exam emails
            if any(k in low for k in ("university", "academic", "college", "assignment", "exam", "deadline", "course", "lecture", "professor")):
                msgs = self.search_emails(
                    keywords="university OR college OR course OR semester OR assignment OR exam OR deadline OR lecture OR professor OR submission OR lab OR quiz",
                    max_results=15,
                )
                if not msgs:
                    recent = self.get_recent_emails(max_results=15)
                    msgs = [m for m in recent if "university" in m.categories]
                dls: list[DeadlineItem] = []
                for m in msgs:
                    dls.extend(m.extracted_deadlines)
                txt, src, status = summarize_emails_detailed(
                    msgs,
                    privacy=self.privacy,
                    use_llm=want_llm,
                    mode=mode,
                    llm_fn=llm_fn,
                    goal=query,
                    heading="University & academic emails",
                )
                if dls and src == "deterministic":
                    txt += "\nDeadlines found:\n" + "\n".join(
                        f"- {d.title}: {d.due_text} (source: gmail:{d.source_label})" for d in dls[:8]
                    )
                return txt, {"service": "gmail", "source": src, "count": len(msgs), "llm_status": status}

            # 3. Emails needing a reply / action
            if any(k in low for k in ("respond to", "reply to", "need to respond", "need to reply", "action required", "things i need to respond", "need my response", "awaiting reply")):
                msgs = self.get_recent_emails(max_results=15)
                needing = filter_emails_needing_response(msgs)
                target = needing or [m for m in msgs if m.is_important or m.is_unread] or msgs
                txt, src, status = summarize_emails_detailed(
                    target,
                    privacy=self.privacy,
                    use_llm=want_llm,
                    mode=mode,
                    llm_fn=llm_fn,
                    goal=query,
                    heading="Emails needing response or action",
                )
                return txt, {"service": "gmail", "source": src, "count": len(target), "llm_status": status}

            # 4. Important emails
            if "important" in low and ("email" in low or "mail" in low or "inbox" in low or "message" in low):
                msgs = self.get_recent_emails(max_results=15)
                imp = [m for m in msgs if m.is_important]
                txt, src, status = summarize_emails_detailed(
                    imp,
                    privacy=self.privacy,
                    use_llm=want_llm,
                    mode=mode,
                    llm_fn=llm_fn,
                    goal=query,
                    heading="Important emails",
                )
                return txt, {"service": "gmail", "source": src, "count": len(imp), "llm_status": status}

            # 5. Unread emails
            if "unread" in low:
                msgs = self.get_unread_emails(max_results=15)
                txt, src, status = summarize_emails_detailed(
                    msgs,
                    privacy=self.privacy,
                    use_llm=want_llm,
                    mode=mode,
                    llm_fn=llm_fn,
                    goal=query,
                    heading="Unread emails",
                )
                return txt, {"service": "gmail", "source": src, "count": len(msgs), "llm_status": status}

            # 6. Latest / general emails
            if any(k in low for k in ("email", "mail", "inbox", "message")):
                msgs = self.get_recent_emails(max_results=15)
                txt, src, status = summarize_emails_detailed(
                    msgs,
                    privacy=self.privacy,
                    use_llm=want_llm,
                    mode=mode,
                    llm_fn=llm_fn,
                    goal=query,
                    heading="Latest emails",
                )
                return txt, {"service": "gmail", "source": src, "count": len(msgs), "llm_status": status}

            if "tomorrow" in low and ("schedule" in low or "meeting" in low or "event" in low or "calendar" in low):
                evs = self.get_tomorrow_events()
                return deterministic_calendar_summary(evs, label="Tomorrow"), {
                    "service": "calendar", "source": "deterministic", "count": len(evs), "llm_status": "not_requested",
                }

            if "week" in low and ("schedule" in low or "meeting" in low or "event" in low or "calendar" in low):
                evs = self.get_week_events()
                return deterministic_calendar_summary(evs, label="This week"), {
                    "service": "calendar", "source": "deterministic", "count": len(evs), "llm_status": "not_requested",
                }

            if "schedule" in low or "meeting" in low or "calendar" in low or "event" in low:
                evs = self.get_today_events()
                return deterministic_calendar_summary(evs, label="Today"), {
                    "service": "calendar", "source": "deterministic", "count": len(evs), "llm_status": "not_requested",
                }

            if "overdue" in low:
                tasks = [t for t in self.get_active_tasks() if t.is_overdue]
                return deterministic_tasks_summary(tasks, label="Overdue tasks"), {
                    "service": "todoist", "source": "deterministic", "count": len(tasks), "llm_status": "not_requested",
                }

            if "finish today" in low or "today's task" in low or "tasks today" in low or "task" in low or "todo" in low:
                tasks = self.get_active_tasks()
                today = [t for t in tasks if t.is_today or t.is_overdue]
                chosen = today or tasks
                return deterministic_tasks_summary(chosen, label="Pending tasks"), {
                    "service": "todoist", "source": "deterministic", "count": len(chosen), "llm_status": "not_requested",
                }
        except PIError as exc:
            return str(exc), {
                "service": getattr(exc, "service", "") or "all",
                "source": "error",
                "count": 0,
                "llm_status": "not_run",
                "error": str(exc),
                "error_type": type(exc).__name__,
            }

        b = self.get_daily_briefing(use_llm=want_llm, mode=mode, llm_fn=llm_fn)
        return format_briefing_text(b), {
            "service": "all",
            "source": b.narrative_source,
            "count": b.unread_email_count + len(b.today_events) + len(b.overdue_tasks) + len(b.today_tasks),
            "llm_status": "ok" if b.narrative_source == "llm" else ("not_requested" if not want_llm else "fallback"),
        }

    def answer_query(
        self,
        query: str,
        *,
        use_llm: bool = False,
        mode: str = "jarvis",
        llm_fn: Optional[Callable[[str], str]] = None,
    ) -> str:
        """Backwards-compatible string wrapper over answer_query_result()."""
        text, _meta = self.answer_query_result(query, use_llm=use_llm, mode=mode, llm_fn=llm_fn)
        return text


_global_lock = threading.Lock()
_global_manager: Optional[PersonalIntelligenceManager] = None


def get_manager() -> PersonalIntelligenceManager:
    global _global_manager
    with _global_lock:
        if _global_manager is None:
            _global_manager = PersonalIntelligenceManager()
        return _global_manager


def set_manager(mgr: Optional[PersonalIntelligenceManager]) -> Optional[PersonalIntelligenceManager]:
    global _global_manager
    with _global_lock:
        prev = _global_manager
        _global_manager = mgr
        return prev
