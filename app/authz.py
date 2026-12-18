from typing import Any

from app.errors import ToolError
from app.store import DataStore


VALID_ROLES = frozenset({"teen", "parent", "coach"})


def authenticate_caller(store: DataStore, caller_id: str, role: str) -> set[str]:
    """Verify caller identity and return the set of student_ids they may access."""
    if not isinstance(role, str) or role not in VALID_ROLES:
        raise ToolError("invalid_request", f"Invalid role '{role}'. Expected one of: teen, parent, coach.")
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError("invalid_request", "caller_id must be a non-empty string.")

    cid = caller_id.strip()
    if role == "teen":
        if cid not in store.students_by_id:
            raise ToolError("forbidden", "Caller is not authorized.")
        return {cid}

    if role == "parent":
        parent = store.parents_by_id.get(cid)
        if parent is None:
            raise ToolError("forbidden", "Caller is not authorized.")
        return set(parent.get("student_ids", []))

    coach = store.coaches_by_id.get(cid)
    if coach is None:
        raise ToolError("forbidden", "Caller is not authorized.")
    return set(coach.get("student_ids", []))


def authorize_student(store: DataStore, caller_id: str, role: str, student_id: str) -> dict[str, Any]:
    """Ensure the caller may access student_id and return the student record."""
    allowed = authenticate_caller(store, caller_id, role)
    if not isinstance(student_id, str) or not student_id.strip():
        raise ToolError("invalid_request", "student_id must be a non-empty string.")

    sid = student_id.strip()
    if sid not in allowed:
        raise ToolError("forbidden", f"Caller '{caller_id}' ({role}) is not authorized to access student '{sid}'.")

    student = store.students_by_id.get(sid)
    if student is None:
        raise ToolError("not_found", f"Student '{sid}' was not found.")
    return student


def redact_student(student: dict[str, Any]) -> dict[str, Any]:
    """Return only the public/tool-safe student fields."""
    return {
        "student_id": student["student_id"],
        "name": student["name"].strip(),
        "grade": student["grade"],
        "coach_id": student["coach_id"],
        "status": student["status"],
    }


def redact_session(store: DataStore, session: dict[str, Any]) -> dict[str, Any]:
    """Return session fields matching the API contract, stripping internal_note and mentor_id."""
    summary_raw = session.get("summary_for_family")
    summary = summary_raw if summary_raw else None
    start_iso = store.parse_datetime(session["start"]).isoformat()
    return {
        "session_id": session["session_id"],
        "student_id": session["student_id"],
        "type": session["type"],
        "mentor_name": session["mentor_name"],
        "start": start_iso,
        "duration_min": session["duration_min"],
        "status": session["status"],
        "summary": summary,
    }


def redact_progress_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Return progress entry fields matching the API contract, stripping logged_by."""
    return {
        "log_id": entry["log_id"],
        "student_id": entry["student_id"],
        "date": entry["date"],
        "text": entry["text"],
    }


def filter_faqs_for_role(faqs: list[dict[str, Any]], role: str) -> list[dict[str, Any]]:
    """Hide internal-only FAQs from teens and parents."""
    if role == "coach":
        return faqs
    return [f for f in faqs if f.get("audience") != "internal"]
