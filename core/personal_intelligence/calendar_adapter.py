"""core/personal_intelligence/calendar_adapter.py — Strictly read-only Google Calendar v3 adapter.

Guarantees:
  - Uses ONLY HTTP GET endpoints under https://www.googleapis.com/calendar/v3/.
  - Converts timestamps into Asia/Kolkata (configurable).
  - Detects overlapping timed events deterministically.
  - Refuses create/update/delete/RSVP operations with ReadOnlyViolationError.
"""
from __future__ import annotations

import datetime
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from core.personal_intelligence.base_adapter import BaseReadOnlyAdapter
from core.personal_intelligence.errors import MalformedResponseError
from core.personal_intelligence.models import DEFAULT_TIMEZONE, CalendarEvent
from core.personal_intelligence.normalizer import clean_plain_text, html_to_safe_text, to_local_iso

CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"

_DEADLINE_WORDS = ("deadline", "due", "submission", "exam", "midterm", "final", "assignment")


def _parse_iso_dt(iso_str: str) -> Optional[datetime.datetime]:
    if not iso_str or len(iso_str) == 10:
        return None
    try:
        return datetime.datetime.fromisoformat(iso_str)
    except Exception:
        return None


def detect_overlaps(events: list[CalendarEvent]) -> tuple[list[CalendarEvent], list[tuple[str, str]]]:
    """Annotate overlapping timed events (all-day events are excluded from overlaps)."""
    timed: list[tuple[int, datetime.datetime, datetime.datetime]] = []
    for idx, ev in enumerate(events):
        if ev.is_all_day:
            continue
        s = _parse_iso_dt(ev.start_iso)
        e = _parse_iso_dt(ev.end_iso)
        if s is not None and e is not None and e > s:
            timed.append((idx, s, e))

    overlap_map: dict[int, list[str]] = {i: [] for i in range(len(events))}
    pairs: list[tuple[str, str]] = []
    for a_pos in range(len(timed)):
        idx_a, sa, ea = timed[a_pos]
        for b_pos in range(a_pos + 1, len(timed)):
            idx_b, sb, eb = timed[b_pos]
            if sa < eb and sb < ea:
                overlap_map[idx_a].append(events[idx_b].title)
                overlap_map[idx_b].append(events[idx_a].title)
                pairs.append((events[idx_a].title, events[idx_b].title))

    updated: list[CalendarEvent] = []
    for idx, ev in enumerate(events):
        ov = tuple(overlap_map.get(idx) or ())
        if ov:
            updated.append(CalendarEvent(
                event_id=ev.event_id,
                title=ev.title,
                start_iso=ev.start_iso,
                end_iso=ev.end_iso,
                is_all_day=ev.is_all_day,
                location=ev.location,
                description=ev.description,
                attendees=ev.attendees,
                organizer=ev.organizer,
                calendar_id=ev.calendar_id,
                is_deadline=ev.is_deadline,
                overlaps_with=ov,
            ))
        else:
            updated.append(ev)
    return updated, pairs


class CalendarAdapter(BaseReadOnlyAdapter):
    service_name = "calendar"

    def __init__(
        self,
        *args,
        timezone: str = DEFAULT_TIMEZONE,
        now_fn: Optional[Callable[[], datetime.datetime]] = None,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.timezone = timezone or DEFAULT_TIMEZONE
        self._tz = ZoneInfo(self.timezone)
        self._now_fn = now_fn or (lambda: datetime.datetime.now(self._tz))

    def _now_local(self) -> datetime.datetime:
        dt = self._now_fn()
        if dt.tzinfo is None:
            return dt.replace(tzinfo=self._tz)
        return dt.astimezone(self._tz)

    def _normalize_event(self, raw: dict[str, Any], calendar_id: str) -> CalendarEvent:
        start_obj = raw.get("start") if isinstance(raw.get("start"), dict) else {}
        end_obj = raw.get("end") if isinstance(raw.get("end"), dict) else {}
        start_raw = start_obj.get("dateTime") or start_obj.get("date") or ""
        end_raw = end_obj.get("dateTime") or end_obj.get("date") or ""
        start_iso, all_day = to_local_iso(start_raw, tz_name=self.timezone)
        end_iso, _ = to_local_iso(end_raw, tz_name=self.timezone)

        title = clean_plain_text(str(raw.get("summary") or "(untitled event)"), max_chars=220)
        desc_raw = str(raw.get("description") or "")
        desc = html_to_safe_text(desc_raw, max_chars=1500) if "<" in desc_raw and ">" in desc_raw else clean_plain_text(desc_raw, max_chars=1500)
        loc = clean_plain_text(str(raw.get("location") or ""), max_chars=240)

        attendees = []
        for att in raw.get("attendees") or []:
            if isinstance(att, dict):
                label = str(att.get("displayName") or att.get("email") or "").strip()
                if label:
                    attendees.append(clean_plain_text(label, max_chars=120))
        org = ""
        if isinstance(raw.get("organizer"), dict):
            org = clean_plain_text(str(raw["organizer"].get("displayName") or raw["organizer"].get("email") or ""), max_chars=120)

        low_blob = f"{title}\n{desc[:400]}".lower()
        is_dl = any(w in low_blob for w in _DEADLINE_WORDS)
        return CalendarEvent(
            event_id=str(raw.get("id") or ""),
            title=title,
            start_iso=start_iso,
            end_iso=end_iso,
            is_all_day=all_day,
            location=loc,
            description=desc,
            attendees=tuple(attendees[:20]),
            organizer=org,
            calendar_id=calendar_id,
            is_deadline=is_dl,
        )

    def list_events(
        self,
        *,
        calendar_id: str = "primary",
        time_min: Optional[datetime.datetime] = None,
        time_max: Optional[datetime.datetime] = None,
        query: str = "",
        max_results: int = 50,
        max_pages: int = 3,
    ) -> list[CalendarEvent]:
        events: list[CalendarEvent] = []
        page_token: Optional[str] = None
        target = max(1, min(250, int(max_results)))
        for _ in range(max(1, int(max_pages))):
            params: dict[str, Any] = {
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": min(250, target - len(events)),
            }
            if time_min is not None:
                params["timeMin"] = time_min.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
            if time_max is not None:
                params["timeMax"] = time_max.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
            if query.strip():
                params["q"] = query.strip()
            if page_token:
                params["pageToken"] = page_token
            data = self._get_json(
                f"{CALENDAR_API_BASE}/calendars/{calendar_id}/events",
                params=params,
                op="list_events",
            )
            if not isinstance(data, dict):
                raise MalformedResponseError("calendar", "Events response was not an object.")
            items = data.get("items") or []
            if not isinstance(items, list):
                raise MalformedResponseError("calendar", "Events items field was not a list.")
            for raw in items:
                if isinstance(raw, dict) and raw.get("status") != "cancelled":
                    events.append(self._normalize_event(raw, calendar_id))
            page_token = str(data["nextPageToken"]) if data.get("nextPageToken") else None
            if not page_token or len(events) >= target:
                break

        annotated, _pairs = detect_overlaps(events[:target])
        return annotated

    def _day_bounds(self, day_offset: int = 0) -> tuple[datetime.datetime, datetime.datetime]:
        now = self._now_local()
        day = (now + datetime.timedelta(days=day_offset)).date()
        start = datetime.datetime(day.year, day.month, day.day, 0, 0, 0, tzinfo=self._tz)
        end = start + datetime.timedelta(days=1)
        return start, end

    def get_today_events(self) -> list[CalendarEvent]:
        s, e = self._day_bounds(0)
        return self.list_events(time_min=s, time_max=e)

    def get_tomorrow_events(self) -> list[CalendarEvent]:
        s, e = self._day_bounds(1)
        return self.list_events(time_min=s, time_max=e)

    def get_week_events(self) -> list[CalendarEvent]:
        s, _ = self._day_bounds(0)
        return self.list_events(time_min=s, time_max=s + datetime.timedelta(days=7))

    def get_upcoming_events(self, *, days: int = 7, max_results: int = 30) -> list[CalendarEvent]:
        now = self._now_local()
        return self.list_events(
            time_min=now,
            time_max=now + datetime.timedelta(days=max(1, min(90, int(days)))),
            max_results=max_results,
        )

    def search_events(self, query: str, *, days_ahead: int = 30) -> list[CalendarEvent]:
        now = self._now_local()
        return self.list_events(
            time_min=now - datetime.timedelta(days=1),
            time_max=now + datetime.timedelta(days=max(1, int(days_ahead))),
            query=query,
        )

    # Explicit read-only guards.
    def create_event(self, *_a, **_kw) -> None:
        self._refuse_write("create_event")

    def update_event(self, *_a, **_kw) -> None:
        self._refuse_write("update_event")

    def delete_event(self, *_a, **_kw) -> None:
        self._refuse_write("delete_event")

    def rsvp_event(self, *_a, **_kw) -> None:
        self._refuse_write("rsvp_event")
