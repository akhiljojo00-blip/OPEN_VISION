"""core/personal_intelligence/todoist_adapter.py — Strictly read-only Todoist API v1 adapter.

Endpoint verified against Todoist API v1 documentation:
  - Base URL: https://api.todoist.com/api/v1
  - Read endpoints: GET /projects, GET /tasks
  - Pagination: cursor-based (`results` array + `next_cursor` token, `limit` up to 200)
  - Auth: Authorization: Bearer <API_TOKEN>

Refuses create/complete/update/delete operations with ReadOnlyViolationError.
"""
from __future__ import annotations

import datetime
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from core.personal_intelligence.auth_manager import TODOIST_API_V1_BASE
from core.personal_intelligence.base_adapter import BaseReadOnlyAdapter
from core.personal_intelligence.errors import MalformedResponseError
from core.personal_intelligence.models import DEFAULT_TIMEZONE, TodoProject, TodoTask
from core.personal_intelligence.normalizer import clean_plain_text, to_local_iso


def _extract_page(data: Any) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Support Todoist API v1 envelope `{"results": [...], "next_cursor": ...}` (and plain lists)."""
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)], None
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        nxt = str(data["next_cursor"]) if data.get("next_cursor") else None
        return [x for x in data["results"] if isinstance(x, dict)], nxt
    raise MalformedResponseError("todoist", "Expected API v1 results array.")


class TodoistAdapter(BaseReadOnlyAdapter):
    service_name = "todoist"

    def __init__(
        self,
        *args,
        base_url: str = TODOIST_API_V1_BASE,
        timezone: str = DEFAULT_TIMEZONE,
        today_fn: Optional[Callable[[], datetime.date]] = None,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.base_url = base_url.rstrip("/")
        self.timezone = timezone or DEFAULT_TIMEZONE
        self._tz = ZoneInfo(self.timezone)
        self._today_fn = today_fn or (lambda: datetime.datetime.now(self._tz).date())

    def get_projects(self, *, max_pages: int = 5) -> list[TodoProject]:
        items: list[TodoProject] = []
        cursor: Optional[str] = None
        for _ in range(max(1, int(max_pages))):
            params: dict[str, Any] = {"limit": 200}
            if cursor:
                params["cursor"] = cursor
            data = self._get_json(f"{self.base_url}/projects", params=params, op="list_projects")
            rows, cursor = _extract_page(data)
            for raw in rows:
                items.append(TodoProject(
                    project_id=str(raw.get("id") or ""),
                    name=clean_plain_text(str(raw.get("name") or "Project"), max_chars=120),
                    color=str(raw.get("color") or ""),
                    is_inbox=bool(raw.get("inbox_project") or raw.get("is_inbox_project", False)),
                ))
            if not cursor:
                break
        return items

    def _normalize_task(self, raw: dict[str, Any], proj_map: dict[str, str], today: datetime.date) -> TodoTask:
        due = raw.get("due") if isinstance(raw.get("due"), dict) else {}
        due_date_str: Optional[str] = str(due["date"])[:10] if due.get("date") else None
        due_dt_iso: Optional[str] = None
        if due.get("datetime"):
            due_dt_iso, _ = to_local_iso(str(due["datetime"]), tz_name=self.timezone)
        elif due.get("date") and "T" in str(due["date"]):
            due_dt_iso, _ = to_local_iso(str(due["date"]), tz_name=self.timezone)
            due_date_str = due_dt_iso[:10]

        is_overdue = False
        is_today = False
        is_upcoming = False
        if due_date_str:
            try:
                d = datetime.date.fromisoformat(due_date_str)
                is_overdue = d < today
                is_today = d == today
                is_upcoming = d > today
            except ValueError:
                pass

        pid = str(raw.get("project_id") or "")
        return TodoTask(
            task_id=str(raw.get("id") or ""),
            content=clean_plain_text(str(raw.get("content") or ""), max_chars=300),
            description=clean_plain_text(str(raw.get("description") or ""), max_chars=1200),
            project_id=pid,
            project_name=proj_map.get(pid, ""),
            priority=max(1, min(4, int(raw.get("priority") or 1))),
            due_date=due_date_str,
            due_datetime_iso=due_dt_iso,
            due_string=clean_plain_text(str(due.get("string") or ""), max_chars=120),
            is_overdue=is_overdue,
            is_today=is_today,
            is_upcoming=is_upcoming,
            labels=tuple(str(x) for x in (raw.get("labels") or ())),
            url=str(raw.get("url") or ""),
        )

    def get_active_tasks(
        self,
        *,
        project_id: Optional[str] = None,
        task_filter: Optional[str] = None,
        max_pages: int = 5,
    ) -> list[TodoTask]:
        try:
            proj_map = {p.project_id: p.name for p in self.get_projects()}
        except Exception:
            proj_map = {}

        today = self._today_fn()
        tasks: list[TodoTask] = []
        cursor: Optional[str] = None
        for _ in range(max(1, int(max_pages))):
            params: dict[str, Any] = {"limit": 200}
            if project_id:
                params["project_id"] = project_id
            if task_filter:
                params["filter"] = task_filter
            if cursor:
                params["cursor"] = cursor
            data = self._get_json(f"{self.base_url}/tasks", params=params, op="list_tasks")
            rows, cursor = _extract_page(data)
            for raw in rows:
                if raw.get("checked") or raw.get("is_completed"):
                    continue
                tasks.append(self._normalize_task(raw, proj_map, today))
            if not cursor:
                break

        # Deterministic sort: highest priority first (4=P1), then earliest due date, then undated.
        tasks.sort(key=lambda t: (-t.priority, t.due_date or "9999-99-99", t.content.lower()))
        return tasks

    def get_overdue_tasks(self) -> list[TodoTask]:
        return [t for t in self.get_active_tasks() if t.is_overdue]

    def get_today_tasks(self) -> list[TodoTask]:
        return [t for t in self.get_active_tasks() if t.is_today]

    def get_upcoming_tasks(self, *, days: int = 7) -> list[TodoTask]:
        today = self._today_fn()
        end = today + datetime.timedelta(days=max(1, int(days)))
        out: list[TodoTask] = []
        for t in self.get_active_tasks():
            if not t.due_date:
                continue
            try:
                d = datetime.date.fromisoformat(t.due_date)
                if today <= d <= end:
                    out.append(t)
            except ValueError:
                pass
        return out

    # Explicit read-only guards.
    def create_task(self, *_a, **_kw) -> None:
        self._refuse_write("create_task")

    def complete_task(self, *_a, **_kw) -> None:
        self._refuse_write("complete_task")

    def update_task(self, *_a, **_kw) -> None:
        self._refuse_write("update_task")

    def delete_task(self, *_a, **_kw) -> None:
        self._refuse_write("delete_task")
