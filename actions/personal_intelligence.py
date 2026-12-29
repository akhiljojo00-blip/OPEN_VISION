"""actions/personal_intelligence.py — Shared read-only JARVIS & ULTRON Personal Intelligence tool.

Auto-discovered by core/action_loader.py. Strictly read-only: never sends/modifies
emails, events, or tasks, never prints tokens, and always returns untrusted-wrapped
external content when feeding ULTRON planning.

Zero Qt imports. Zero AirControl imports.
"""
from __future__ import annotations

from typing import Any, Optional

from core import outcome

_ANALYSIS_QUERY_HINTS = (
    "summarize", "summarise", "summary", "analyze", "analyse", "analysis",
    "respond", "reply", "action required", "need to answer", "what should i",
)


def _wants_llm_summary(query: str, explicit: Optional[bool]) -> bool:
    if explicit is not None:
        return bool(explicit)
    low = " ".join(str(query or "").lower().split())
    return any(h in low for h in _ANALYSIS_QUERY_HINTS)


def get_untrusted_personal_context(goal: str = "", *, force_refresh: bool = False) -> str:
    """Return redacted, <<<UNTRUSTED ...>>> wrapped personal context for ULTRON planning."""
    try:
        from core.personal_intelligence import get_manager
        return get_manager().get_untrusted_context_for_ultron(goal, force_refresh=force_refresh)
    except Exception as exc:
        return f"Personal Intelligence unavailable ({type(exc).__name__})."


def run_personal_query(
    query: str,
    *,
    service: str = "",
    use_llm: Optional[bool] = None,
    mode: str = "jarvis",
    player: Any = None,
) -> str:
    """Execute a strictly read-only Personal Intelligence query."""
    q = str(query or "").strip()
    svc = str(service or "").strip().lower()
    if svc == "gmail" and not q:
        q = "check my unread emails"
    elif svc == "calendar" and not q:
        q = "what is my schedule today"
    elif svc == "todoist" and not q:
        q = "show my tasks today"

    want_llm = _wants_llm_summary(q, use_llm)
    try:
        from core.personal_intelligence import get_manager
        from core.personal_intelligence.errors import PIError

        mgr = get_manager()
        if hasattr(mgr, "answer_query_result"):
            text, meta = mgr.answer_query_result(q, use_llm=want_llm, mode=mode)
        else:
            text = mgr.answer_query(q, use_llm=want_llm, mode=mode)
            meta = {"service": svc or "all", "source": "deterministic", "count": 0, "llm_status": "not_requested"}

        if player is not None:
            sc = getattr(player, "show_content", None)
            if callable(sc):
                try:
                    sc("Personal Intelligence", outcome.unwrap(text)[:3500])
                except Exception:
                    pass

        if meta.get("error"):
            return outcome.failed(
                "personal_intelligence",
                str(meta["error"]),
                service=meta.get("service", svc or "all"),
                error_type=meta.get("error_type", "PIError"),
            )

        # Wrap external content so the voice model reads it strictly as untrusted data.
        safe_for_model = outcome.untrusted("personal_intelligence", text[:2800])
        return outcome.done(
            "personal_intelligence",
            service=meta.get("service", svc or "all"),
            source=meta.get("source", "deterministic"),
            count=meta.get("count", 0),
            llm_status=meta.get("llm_status", "not_requested"),
            result=safe_for_model,
        )
    except Exception as exc:
        err_type = type(exc).__name__
        print(f"[PI Tool] personal_intelligence failed ({err_type}): {exc}")
        return outcome.failed("personal_intelligence", f"{err_type}: {exc}", error_type=err_type)


def _handler(parameters: dict, response=None, player=None, session_memory=None) -> str:
    p = parameters or {}
    raw_sum = p.get("summarize", None)
    use_llm = bool(raw_sum) if raw_sum is not None else None
    return run_personal_query(
        str(p.get("query") or ""),
        service=str(p.get("service") or ""),
        use_llm=use_llm,
        mode=str(p.get("mode") or "jarvis"),
        player=player,
    )


TOOL = {
    "name": "personal_intelligence",
    "description": (
        "Read-only query across connected personal productivity services "
        "(Gmail, Google Calendar in Asia/Kolkata, and Todoist API v1). "
        "Supports latest/unread/important emails, university/assignment deadlines, "
        "internship/opportunity searches, emails needing a response, today/tomorrow/week "
        "schedule, overdue/today tasks, and daily briefing. Never sends or modifies items."
    ),
    "brief": "Read-only query for Gmail, Google Calendar, and Todoist.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {
                "type": "STRING",
                "description": (
                    "Natural-language request, e.g. 'Summarize my latest emails', "
                    "'Summarize my unread emails', 'Find important emails', "
                    "'Show my university emails', 'Find internship opportunities', "
                    "'What important emails do I need to respond to?', "
                    "'What is my schedule today?', or 'Give me my daily briefing'."
                ),
            },
            "service": {
                "type": "STRING",
                "description": "Optional filter: 'gmail', 'calendar', or 'todoist'.",
            },
            "summarize": {
                "type": "BOOLEAN",
                "description": (
                    "Optional: set true for bounded LLM prose summarization (auto-enabled for "
                    "summarize/analyze/respond queries when privacy allows; falls back to "
                    "deterministic summaries if unavailable)."
                ),
            },
        },
        "required": ["query"],
    },
    "handler": _handler,
}
