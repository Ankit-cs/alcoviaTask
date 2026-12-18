import re
from datetime import date, timedelta
from typing import Any

from app.authz import (
    authenticate_caller,
    authorize_student,
    filter_faqs_for_role,
    redact_progress_entry,
    redact_session,
    redact_student,
)
from app.errors import ToolError
from app.store import DataStore


STOPWORDS = frozenset({
    "a", "an", "and", "are", "be", "can", "do", "does", "for", "from", "get",
    "how", "i", "in", "is", "it", "my", "of", "on", "or", "the", "there", "to",
    "what", "when", "where", "which", "who", "with", "you", "your",
})

WINTER_BREAK_START = date(2026, 12, 30)
WINTER_BREAK_END = date(2027, 1, 3)
MIN_RESCHEDULE_NOTICE = timedelta(hours=12)
MAX_RESCHEDULES_PER_MONTH = 3


def _tokenize(text: str) -> set[str]:
    return {
        tok for tok in re.findall(r"[a-z0-9]+", text.lower())
        if tok not in STOPWORDS and len(tok) > 1
    }


def _parse_iso_date(value: Any, field_name: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ToolError("invalid_request", f"'{field_name}' must be a YYYY-MM-DD date string.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ToolError("invalid_request", f"Invalid date for '{field_name}': '{value}'. Expected YYYY-MM-DD.") from exc


def list_students(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    allowed = authenticate_caller(store, caller_id, role)
    name_filter = args.get("name")
    if name_filter is not None and not isinstance(name_filter, str):
        raise ToolError("invalid_request", "'name' must be a string.")

    needle = name_filter.strip().lower() if name_filter else ""
    matched = []
    for student in store.students:
        if student["student_id"] not in allowed:
            continue
        clean_name = student["name"].strip().lower()
        if needle and needle not in clean_name:
            continue
        matched.append(redact_student(student))

    return {"students": matched}


def get_roadmap(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    student = authorize_student(store, caller_id, role, student_id)
    roadmap = store.roadmaps_by_student.get(student["student_id"])
    if roadmap is None:
        raise ToolError("not_found", f"No roadmap has been created yet for student '{student['student_id']}'.")

    return {
        "student_id": roadmap["student_id"],
        "updated_at": roadmap["updated_at"],
        "goals": roadmap["goals"],
    }


def list_sessions(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    student = authorize_student(store, caller_id, role, student_id)
    status_filter = args.get("status")
    if status_filter is not None and status_filter not in ("upcoming", "past"):
        raise ToolError("invalid_request", "status must be 'upcoming', 'past', or omitted.")

    items: list[tuple[Any, dict[str, Any]]] = []
    for session in store.sessions:
        if session["student_id"] != student["student_id"]:
            continue
        start_dt = store.parse_datetime(session["start"])
        if status_filter == "upcoming":
            if start_dt < store.now or session["status"] != "scheduled":
                continue
        elif status_filter == "past":
            if start_dt >= store.now:
                continue
        items.append((start_dt, redact_session(store, session)))

    items.sort(key=lambda pair: pair[0])
    return {"sessions": [item for _, item in items]}


def get_progress(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    student = authorize_student(store, caller_id, role, student_id)

    from_raw = args.get("from")
    to_raw = args.get("to")
    from_date = _parse_iso_date(from_raw, "from") if from_raw is not None else None
    to_date = _parse_iso_date(to_raw, "to") if to_raw is not None else None

    if from_date and to_date and from_date > to_date:
        raise ToolError("invalid_request", "'from' date cannot be after 'to' date.")

    entries = []
    for entry in store.progress_logs:
        if entry["student_id"] != student["student_id"]:
            continue
        entry_date = date.fromisoformat(entry["date"])
        if from_date and entry_date < from_date:
            continue
        if to_date and entry_date > to_date:
            continue
        entries.append(redact_progress_entry(entry))

    entries.sort(key=lambda item: item["date"])
    return {"entries": entries}


def search_faqs(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    authenticate_caller(store, caller_id, role)
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ToolError("invalid_request", "'query' must be a non-empty string.")

    query_tokens = _tokenize(query)
    if not query_tokens:
        return {"results": []}

    visible_faqs = filter_faqs_for_role(store.faqs, role)
    scored: list[tuple[float, str, dict[str, Any]]] = []

    for faq in visible_faqs:
        q_tokens = _tokenize(faq["question"])
        a_tokens = _tokenize(faq["answer"])
        c_tokens = _tokenize(faq.get("category", ""))

        q_hits = len(query_tokens & q_tokens)
        a_hits = len(query_tokens & a_tokens)
        c_hits = len(query_tokens & c_tokens)
        score = (q_hits * 3.0) + (a_hits * 1.0) + (c_hits * 1.5)

        if score <= 0:
            continue
        # Require at least half of meaningful query tokens to match (or 2+ tokens) to avoid weak guesses
        matched_tokens = len(query_tokens & (q_tokens | a_tokens | c_tokens))
        if len(query_tokens) >= 2 and matched_tokens < 2 and q_hits == 0:
            continue

        scored.append((
            score,
            faq["updated_at"],
            {
                "faq_id": faq["faq_id"],
                "question": faq["question"],
                "answer": faq["answer"],
                "updated_at": faq["updated_at"],
            },
        ))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return {"results": [item[2] for item in scored]}


def reschedule_session(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    allowed = authenticate_caller(store, caller_id, role)

    session_id = args.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        raise ToolError("invalid_request", "'session_id' must be a non-empty string.")
    sid = session_id.strip()

    session = store.sessions_by_id.get(sid)
    if session is None:
        raise ToolError("not_found", f"Session '{sid}' was not found.")

    if session["student_id"] not in allowed:
        raise ToolError("forbidden", f"Caller '{caller_id}' ({role}) is not authorized for session '{sid}'.")

    if session["status"] != "scheduled":
        raise ToolError("invalid_request", f"Session '{sid}' cannot be rescheduled because its status is '{session['status']}'.")

    current_start = store.parse_datetime(session["start"])
    if current_start < store.now:
        raise ToolError("invalid_request", f"Session '{sid}' is in the past and cannot be rescheduled.")

    if (current_start - store.now) < MIN_RESCHEDULE_NOTICE:
        raise ToolError("invalid_request", "Sessions require at least 12 hours' notice to reschedule.")

    new_dt_raw = args.get("new_datetime")
    if isinstance(new_dt_raw, str) and new_dt_raw.strip() and "T" not in new_dt_raw and " " not in new_dt_raw.strip():
        raise ToolError(
            "needs_clarification",
            "Please provide a specific time in addition to the date (ISO-8601 datetime, e.g. '2026-12-28T17:30:00+05:30').",
        )
    try:
        new_start = store.parse_datetime(new_dt_raw)
    except ValueError as exc:
        raise ToolError("invalid_request", f"Invalid 'new_datetime': '{new_dt_raw}'. Expected ISO-8601 datetime.") from exc

    if (new_start - store.now) < MIN_RESCHEDULE_NOTICE:
        raise ToolError("invalid_request", "New session time must be at least 12 hours in the future.")

    new_date = new_start.date()
    if WINTER_BREAK_START <= new_date <= WINTER_BREAK_END:
        raise ToolError("invalid_request", "No sessions can be scheduled during the winter break (30 Dec to 3 Jan).")

    month_key = (session["student_id"], store.now.strftime("%Y-%m"))
    if store.reschedules_per_student_month[month_key] >= MAX_RESCHEDULES_PER_MONTH:
        raise ToolError("invalid_request", "This student has reached the maximum of 3 rescheduled sessions this month.")

    duration = timedelta(minutes=session["duration_min"])
    new_end = new_start + duration
    for other in store.sessions:
        if other["session_id"] == sid or other["status"] != "scheduled":
            continue
        same_student = other["student_id"] == session["student_id"]
        same_mentor = other.get("mentor_id") and other.get("mentor_id") == session.get("mentor_id")
        if not (same_student or same_mentor):
            continue
        other_start = store.parse_datetime(other["start"])
        other_end = other_start + timedelta(minutes=other["duration_min"])
        if new_start < other_end and other_start < new_end:
            raise ToolError("invalid_request", "The requested time conflicts with an existing scheduled session.")

    old_start_iso = session["start"]
    session["start"] = new_start.isoformat()
    store.reschedules_per_student_month[month_key] += 1
    store.append_action({
        "tool": "reschedule_session",
        "caller_id": caller_id,
        "role": role,
        "session_id": sid,
        "student_id": session["student_id"],
        "old_start": old_start_iso,
        "new_start": session["start"],
    })

    return {"session": redact_session(store, session)}


def escalate_to_coach(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    student = authorize_student(store, caller_id, role, student_id)

    reason = args.get("reason")
    summary = args.get("summary")
    if not isinstance(reason, str) or not reason.strip():
        raise ToolError("invalid_request", "'reason' must be a non-empty string.")
    if not isinstance(summary, str) or not summary.strip():
        raise ToolError("invalid_request", "'summary' must be a non-empty string.")

    task_id = store.next_task_id()
    task = {
        "task_id": task_id,
        "student_id": student["student_id"],
        "coach_id": student["coach_id"],
        "reason": reason.strip(),
    }
    store.append_action({
        "tool": "escalate_to_coach",
        "caller_id": caller_id,
        "role": role,
        **task,
        "summary": summary.strip(),
    })

    return {"task": task}


def log_feedback(store: DataStore, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    student = authorize_student(store, caller_id, role, student_id)

    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolError("invalid_request", "'text' must be a non-empty string.")

    feedback_id = store.next_feedback_id()
    feedback = {
        "feedback_id": feedback_id,
        "student_id": student["student_id"],
    }
    store.append_action({
        "tool": "log_feedback",
        "caller_id": caller_id,
        "role": role,
        **feedback,
        "text": text.strip(),
    })

    return {"feedback": feedback}


TOOL_HANDLERS = {
    "list_students": list_students,
    "get_roadmap": get_roadmap,
    "list_sessions": list_sessions,
    "get_progress": get_progress,
    "search_faqs": search_faqs,
    "reschedule_session": reschedule_session,
    "escalate_to_coach": escalate_to_coach,
    "log_feedback": log_feedback,
}
