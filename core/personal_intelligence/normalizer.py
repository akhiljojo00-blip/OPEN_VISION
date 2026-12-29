"""core/personal_intelligence/normalizer.py — Safe HTML stripping, Asia/Kolkata conversion,
deadline/action-item extraction, category tagging, and prompt-injection wrapping.
"""
from __future__ import annotations

import datetime
import html
import re
from html.parser import HTMLParser
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from core.personal_intelligence.models import DEFAULT_TIMEZONE, DeadlineItem
from core.ultron import safety

_IST = ZoneInfo(DEFAULT_TIMEZONE)

_SKIP_TAGS = frozenset({"script", "style", "head", "noscript", "svg", "iframe", "object"})
_BLOCK_TAGS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"})

_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NL_RE = re.compile(r"\n{3,}")

# Heuristic categories (deterministic, zero LLM calls).
_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "university": (
        "university", "college", "course", "semester", "assignment", "exam",
        "midterm", "final", "lecture", "professor", "syllabus", "submission",
        "grade", "gpa", "campus", "lab", "quiz", "homework", ".edu",
    ),
    "project": (
        "project", "milestone", "sprint", "pull request", "repository", "github",
        "release", "deadline", "deliverable", "deployment", "review", "roadmap",
    ),
    "work": (
        "meeting", "invoice", "contract", "client", "onboarding", "interview",
        "payroll", "hr ", "standup", "report", "action required", "urgent",
    ),
    "opportunities": (
        "internship", "intern ", "internships", "opportunity", "opportunities",
        "career", "hiring", "recruiter", "fellowship", "placement",
        "job opening", "shortlisted", "graduate role", "summer program",
    ),
}

_IMPORTANT_KEYWORDS = (
    "urgent", "action required", "deadline", "due ", "overdue", "exam",
    "assignment", "submission", "interview", "important", "reminder", "asap",
)

_DEADLINE_RE = re.compile(
    r"(?:\b(?:due|deadline|submit\s+by|before|expires?\s+on|by)\b[:\s-]*"
    r"(?P<when>(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:,?\s+\d{4})?|"
    r"tomorrow|today|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r"(?:\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?))",
    re.I,
)

_ACTION_LINE_RE = re.compile(
    r"^\s*(?:[-*•]|\d+[.)])\s*(?P<item>(?:please\s+)?(?:submit|review|complete|send|prepare|join|attend|read|finish|upload|update|reply)\b.{5,140})$",
    re.I | re.M,
)


class _SafeTextExtractor(HTMLParser):
    """Strips tags/scripts/styles without fetching any external images or resources."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and t in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth == 0 and t in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._chunks.append(data)

    def text(self) -> str:
        raw = "".join(self._chunks)
        raw = _WS_RE.sub(" ", raw)
        lines = [ln.strip() for ln in raw.splitlines()]
        joined = "\n".join(ln for ln in lines if ln)
        return _NL_RE.sub("\n\n", joined).strip()


def html_to_safe_text(raw_html: str, *, max_chars: int = 4000) -> str:
    """Convert untrusted email/calendar HTML into clean redacted plain text."""
    if not raw_html:
        return ""
    parser = _SafeTextExtractor()
    try:
        parser.feed(str(raw_html))
        parser.close()
        out = parser.text()
    except Exception:
        out = html.unescape(re.sub(r"<[^>]+>", " ", str(raw_html)))
        out = _WS_RE.sub(" ", out).strip()
    out = safety.redact(out)
    return out[:max_chars]


def clean_plain_text(text: str, *, max_chars: int = 4000) -> str:
    """Normalize and redact plain external text."""
    if not text:
        return ""
    s = html.unescape(str(text))
    s = _WS_RE.sub(" ", s)
    s = "\n".join(ln.strip() for ln in s.splitlines() if ln.strip())
    s = safety.redact(s)
    return s[:max_chars]


def wrap_untrusted_content(source: str, text: str, *, max_chars: int = 2000) -> str:
    """Redact AND isolate external service text before supplying it to any LLM."""
    return safety.wrap_untrusted(source, safety.redact(str(text or "")[:max_chars]))


def to_local_iso(raw_ts: str | int | float | None, *, tz_name: str = DEFAULT_TIMEZONE) -> tuple[str, bool]:
    """Convert ISO/RFC-2822/epoch timestamps to local timezone (default Asia/Kolkata).

    Returns (iso_string, is_all_day).
    """
    tz = ZoneInfo(tz_name or DEFAULT_TIMEZONE)
    if raw_ts is None or raw_ts == "":
        return "", False
    if isinstance(raw_ts, (int, float)):
        # Gmail internalDate is often milliseconds.
        val = float(raw_ts)
        if val > 1e12:
            val /= 1000.0
        dt = datetime.datetime.fromtimestamp(val, tz=datetime.timezone.utc).astimezone(tz)
        return dt.isoformat(timespec="minutes"), False

    s = str(raw_ts).strip()
    if not s:
        return "", False
    # Pure YYYY-MM-DD (all-day calendar event or Todoist due.date).
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s, True
    # ISO 8601
    try:
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(tz).isoformat(timespec="minutes"), False
    except Exception:
        pass
    # RFC 2822 email Date header
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(tz).isoformat(timespec="minutes"), False
    except Exception:
        return s, False


def classify_email_categories(sender: str, subject: str, body: str, labels: Iterable[str] = ()) -> tuple[str, ...]:
    blob = f"{sender}\n{subject}\n{body[:1200]}\n{' '.join(labels)}".lower()
    cats = []
    for cat, kws in _CATEGORY_KEYWORDS.items():
        if any(k in blob for k in kws):
            cats.append(cat)
    return tuple(cats)


def is_important_email(subject: str, body: str, labels: Iterable[str] = (), categories: Iterable[str] = ()) -> bool:
    lbl_set = {str(x).upper() for x in labels}
    if "IMPORTANT" in lbl_set or "STARRED" in lbl_set:
        return True
    blob = f"{subject}\n{body[:800]}".lower()
    if any(k in blob for k in _IMPORTANT_KEYWORDS):
        return True
    if "university" in set(categories) and any(w in blob for w in ("assignment", "exam", "due", "deadline", "submission")):
        return True
    return False


def extract_deadlines(
    text: str,
    *,
    source_service: str,
    source_id: str,
    source_label: str,
    max_items: int = 5,
) -> tuple[DeadlineItem, ...]:
    """Deterministically extract deadlines while keeping exact source references."""
    if not text:
        return ()
    seen: set[str] = set()
    items: list[DeadlineItem] = []
    for m in _DEADLINE_RE.finditer(text):
        when = " ".join(m.group("when").split())
        key = when.lower()
        if key in seen:
            continue
        seen.add(key)
        start = max(0, m.start() - 35)
        end = min(len(text), m.end() + 25)
        snippet = " ".join(text[start:end].split())
        items.append(DeadlineItem(
            title=source_label[:80] or snippet[:80],
            due_text=when,
            due_iso=when if re.fullmatch(r"\d{4}-\d{2}-\d{2}", when) else None,
            source_service=source_service,
            source_id=source_id,
            source_label=source_label[:120],
            confidence="heuristic",
        ))
        if len(items) >= max_items:
            break
    return tuple(items)


def extract_action_items(text: str, *, max_items: int = 6) -> tuple[str, ...]:
    if not text:
        return ()
    out: list[str] = []
    seen: set[str] = set()
    for m in _ACTION_LINE_RE.finditer(text):
        item = " ".join(m.group("item").split())[:140]
        low = item.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(safety.redact(item))
        if len(out) >= max_items:
            break
    return tuple(out)
