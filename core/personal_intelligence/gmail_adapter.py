"""core/personal_intelligence/gmail_adapter.py — Strictly read-only Gmail REST API v1 adapter.

Guarantees:
  - Uses ONLY HTTP GET endpoints under https://gmail.googleapis.com/gmail/v1/users/me/.
  - Reading a message NEVER modifies labels or marks it as read.
  - Attachments are surfaced as metadata only (NEVER auto-downloaded).
  - Any attempt to send, forward, archive, delete, or modify raises ReadOnlyViolationError.
"""
from __future__ import annotations

import base64
from typing import Any, Optional

from core.personal_intelligence.base_adapter import BaseReadOnlyAdapter
from core.personal_intelligence.errors import MalformedResponseError
from core.personal_intelligence.models import (
    DEFAULT_TIMEZONE,
    AttachmentInfo,
    EmailMessage,
    EmailThread,
)
from core.personal_intelligence.normalizer import (
    classify_email_categories,
    clean_plain_text,
    extract_action_items,
    extract_deadlines,
    html_to_safe_text,
    is_important_email,
    to_local_iso,
)

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


def _decode_b64url(data: str) -> str:
    if not data:
        return ""
    padded = data + "=" * ((4 - len(data) % 4) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _extract_headers(payload: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for h in payload.get("headers") or []:
        if isinstance(h, dict) and h.get("name"):
            headers[str(h["name"]).lower()] = str(h.get("value") or "")
    return headers


def _walk_payload(payload: dict[str, Any]) -> tuple[str, str, list[AttachmentInfo]]:
    """Extract (plain_text, html_text, attachment_metadata) without downloading attachments."""
    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[AttachmentInfo] = []

    def _visit(part: dict[str, Any]) -> None:
        if not isinstance(part, dict):
            return
        mime = str(part.get("mimeType") or "").lower()
        filename = str(part.get("filename") or "").strip()
        body = part.get("body") if isinstance(part.get("body"), dict) else {}
        if filename or body.get("attachmentId"):
            attachments.append(AttachmentInfo(
                filename=filename or "attachment",
                mime_type=mime or "application/octet-stream",
                size_bytes=int(body.get("size") or 0),
                attachment_id=str(body.get("attachmentId") or ""),
            ))
            return
        data = str(body.get("data") or "")
        if data:
            if mime == "text/plain":
                plain_parts.append(_decode_b64url(data))
            elif mime == "text/html":
                html_parts.append(_decode_b64url(data))
        for sub in part.get("parts") or []:
            _visit(sub)

    _visit(payload)
    return "\n".join(plain_parts), "\n".join(html_parts), attachments


def build_gmail_query(
    *,
    unread_only: bool = False,
    sender: str = "",
    subject: str = "",
    after_date: str = "",
    before_date: str = "",
    keywords: str = "",
    labels: tuple[str, ...] | list[str] = (),
) -> str:
    """Build a safe Gmail search query string."""
    parts: list[str] = []
    if unread_only:
        parts.append("is:unread")
    if sender.strip():
        parts.append(f"from:{sender.strip()}")
    if subject.strip():
        s = subject.strip().replace('"', "")
        parts.append(f'subject:"{s}"' if " " in s else f"subject:{s}")
    if after_date.strip():
        parts.append(f"after:{after_date.strip()}")
    if before_date.strip():
        parts.append(f"before:{before_date.strip()}")
    for lbl in labels:
        lclean = str(lbl or "").strip()
        if lclean:
            parts.append(f"label:{lclean}")
    if keywords.strip():
        parts.append(keywords.strip())
    return " ".join(parts).strip()


class GmailAdapter(BaseReadOnlyAdapter):
    service_name = "gmail"

    def __init__(self, *args, timezone: str = DEFAULT_TIMEZONE, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.timezone = timezone or DEFAULT_TIMEZONE

    def get_profile(self) -> dict[str, Any]:
        data = self._get_json(f"{GMAIL_API_BASE}/profile", op="profile")
        if not isinstance(data, dict):
            raise MalformedResponseError("gmail", "Profile response was not an object.")
        return {
            "emailAddress": str(data.get("emailAddress") or ""),
            "messagesTotal": int(data.get("messagesTotal") or 0),
            "threadsTotal": int(data.get("threadsTotal") or 0),
        }

    def list_message_ids(
        self,
        *,
        query: str = "",
        max_results: int = 20,
        page_token: Optional[str] = None,
    ) -> tuple[list[str], Optional[str]]:
        """Return (message_ids, next_page_token). Paginated and strictly read-only."""
        params: dict[str, Any] = {"maxResults": max(1, min(100, int(max_results)))}
        if query:
            params["q"] = query
        if page_token:
            params["pageToken"] = page_token
        data = self._get_json(f"{GMAIL_API_BASE}/messages", params=params, op="list_messages")
        if not isinstance(data, dict):
            raise MalformedResponseError("gmail", "Messages list response was not an object.")
        msgs = data.get("messages") or []
        if not isinstance(msgs, list):
            raise MalformedResponseError("gmail", "Messages field was not a list.")
        ids = [str(m["id"]) for m in msgs if isinstance(m, dict) and m.get("id")]
        next_tok = str(data["nextPageToken"]) if data.get("nextPageToken") else None
        return ids, next_tok

    def get_message(self, message_id: str, *, include_body: bool = True) -> EmailMessage:
        """Fetch one message read-only (never alters UNREAD or other labels)."""
        data = self._get_json(
            f"{GMAIL_API_BASE}/messages/{message_id}",
            params={"format": "full" if include_body else "metadata"},
            op="get_message",
        )
        if not isinstance(data, dict):
            raise MalformedResponseError("gmail", "Message payload was not an object.")
        return self._normalize_message(data, include_body=include_body)

    def _normalize_message(self, data: dict[str, Any], *, include_body: bool = True) -> EmailMessage:
        payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
        hdrs = _extract_headers(payload)
        sender = clean_plain_text(hdrs.get("from", ""), max_chars=200)
        subject = clean_plain_text(hdrs.get("subject", "(no subject)"), max_chars=260)
        snippet = clean_plain_text(str(data.get("snippet") or ""), max_chars=400)

        ts_raw = hdrs.get("date") or data.get("internalDate")
        ts_iso, _ = to_local_iso(ts_raw, tz_name=self.timezone)

        labels = tuple(str(x) for x in (data.get("labelIds") or ()))
        is_unread = "UNREAD" in {x.upper() for x in labels}

        plain_txt, html_txt, attachments = _walk_payload(payload)
        body_text = ""
        if include_body:
            if plain_txt.strip():
                body_text = clean_plain_text(plain_txt, max_chars=4000)
            elif html_txt.strip():
                body_text = html_to_safe_text(html_txt, max_chars=4000)

        analysis_text = body_text or snippet
        categories = classify_email_categories(sender, subject, analysis_text, labels)
        important = is_important_email(subject, analysis_text, labels, categories)
        deadlines = extract_deadlines(
            f"{subject}\n{analysis_text}",
            source_service="gmail",
            source_id=str(data.get("id") or ""),
            source_label=subject,
        )
        actions = extract_action_items(analysis_text)

        return EmailMessage(
            message_id=str(data.get("id") or ""),
            thread_id=str(data.get("threadId") or ""),
            sender=sender,
            subject=subject,
            timestamp_iso=ts_iso,
            snippet=snippet,
            body_text=body_text,
            labels=labels,
            is_unread=is_unread,
            is_important=important,
            categories=categories,
            attachments=tuple(attachments),
            extracted_deadlines=deadlines,
            action_items=actions,
        )

    def fetch_messages(
        self,
        *,
        unread_only: bool = False,
        sender: str = "",
        subject: str = "",
        after_date: str = "",
        before_date: str = "",
        keywords: str = "",
        labels: tuple[str, ...] | list[str] = (),
        max_results: int = 15,
        include_body: bool = True,
        max_pages: int = 3,
    ) -> list[EmailMessage]:
        """Search/fetch messages with bounded pagination (read-only)."""
        q = build_gmail_query(
            unread_only=unread_only,
            sender=sender,
            subject=subject,
            after_date=after_date,
            before_date=before_date,
            keywords=keywords,
            labels=labels,
        )
        target = max(1, min(100, int(max_results)))
        collected_ids: list[str] = []
        page_token: Optional[str] = None
        for _ in range(max(1, int(max_pages))):
            batch_max = min(100, target - len(collected_ids))
            if batch_max <= 0:
                break
            ids, page_token = self.list_message_ids(
                query=q, max_results=batch_max, page_token=page_token,
            )
            collected_ids.extend(ids)
            if not page_token or len(collected_ids) >= target:
                break
        messages: list[EmailMessage] = []
        for mid in collected_ids[:target]:
            messages.append(self.get_message(mid, include_body=include_body))
        return messages

    def fetch_unread(self, *, max_results: int = 15, include_body: bool = True) -> list[EmailMessage]:
        return self.fetch_messages(unread_only=True, max_results=max_results, include_body=include_body)

    def get_thread(self, thread_id: str, *, include_body: bool = True) -> EmailThread:
        data = self._get_json(
            f"{GMAIL_API_BASE}/threads/{thread_id}",
            params={"format": "full" if include_body else "metadata"},
            op="get_thread",
        )
        if not isinstance(data, dict):
            raise MalformedResponseError("gmail", "Thread response was not an object.")
        raw_msgs = data.get("messages") or []
        msgs = [self._normalize_message(m, include_body=include_body) for m in raw_msgs if isinstance(m, dict)]
        participants = tuple(sorted({m.sender for m in msgs if m.sender}))
        subj = msgs[0].subject if msgs else "(no subject)"
        latest = max((m.timestamp_iso for m in msgs if m.timestamp_iso), default="")
        unread_cnt = sum(1 for m in msgs if m.is_unread)
        return EmailThread(
            thread_id=str(data.get("id") or thread_id),
            subject=subj,
            messages=tuple(msgs),
            participants=participants,
            latest_timestamp_iso=latest,
            unread_count=unread_cnt,
        )

    # Explicit read-only guards — never allow write/modify/send operations.
    def send_message(self, *_a, **_kw) -> None:
        self._refuse_write("send_message")

    def delete_message(self, *_a, **_kw) -> None:
        self._refuse_write("delete_message")

    def modify_labels(self, *_a, **_kw) -> None:
        self._refuse_write("modify_labels")

    def archive_message(self, *_a, **_kw) -> None:
        self._refuse_write("archive_message")
