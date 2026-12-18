from typing import Any


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_students",
        "description": (
            "List the students that the caller is authorized to view/act for, optionally filtered by a "
            "case-insensitive substring of the student's name. Call this first when the user refers to a "
            "student by name (e.g. a parent with multiple children or a coach) and you need their student_id. "
            "Never guess a student_id. Errors: forbidden (unknown caller), invalid_request (bad role/args)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional name or partial name to filter authorized students (case-insensitive).",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": (
            "Retrieve a student's personal roadmap (goals, milestones, statuses, and due dates). "
            "Requires an authorized student_id. Returns not_found if a newly onboarded student does not have "
            "a roadmap yet, or forbidden if the caller is not linked to that student."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Target student ID (e.g. 'ST001').",
                }
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sessions",
        "description": (
            "List mentor sessions for an authorized student, sorted earliest-first. "
            "Use status='upcoming' for scheduled sessions at or after the current time, status='past' for "
            "sessions before the current time, or omit status to see all sessions (including cancelled ones). "
            "Internal coach/mentor notes are never returned to teens or parents. "
            "Errors: forbidden (unauthorized student), invalid_request (invalid status)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Target student ID (e.g. 'ST001').",
                },
                "status": {
                    "type": "string",
                    "enum": ["upcoming", "past"],
                    "description": "Optional filter: 'upcoming' or 'past'. Omit to return all sessions.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_progress",
        "description": (
            "Fetch dated progress log entries for an authorized student, sorted earliest-first. "
            "Optional 'from' and 'to' dates (YYYY-MM-DD, inclusive) filter the date range. "
            "Errors: forbidden (unauthorized student), invalid_request (invalid date format or from > to)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Target student ID (e.g. 'ST012').",
                },
                "from": {
                    "type": "string",
                    "format": "date",
                    "description": "Optional inclusive start date in YYYY-MM-DD format.",
                },
                "to": {
                    "type": "string",
                    "format": "date",
                    "description": "Optional inclusive end date in YYYY-MM-DD format.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_faqs",
        "description": (
            "Search Alcovia programme FAQs for policy, schedule, payment, or support questions. "
            "Results are ranked by relevance and recency (newer updated_at wins when policies change). "
            "Internal staff FAQs are automatically excluded for teens and parents. "
            "If no FAQ matches, returns an empty results list rather than guessing. "
            "Errors: invalid_request (empty query), forbidden (unknown caller)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language question or keywords to search FAQs.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_session",
        "description": (
            "Move an upcoming scheduled session to a new ISO-8601 datetime (e.g. '2026-12-28T17:30:00+05:30'). "
            "Enforces Alcovia policy: caller must be authorized for the session's student; session must be "
            "'scheduled' and in the future; at least 12 hours' notice from now is required both for the "
            "original session and the new time; no sessions are allowed during winter break (Dec 30 to Jan 3); "
            "max 3 reschedules per student per month; and no overlapping booked sessions for the student or mentor. "
            "Errors: forbidden, not_found (unknown session_id), invalid_request (policy violation or bad datetime)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "ID of the session to reschedule (e.g. 'S005').",
                },
                "new_datetime": {
                    "type": "string",
                    "format": "date-time",
                    "description": "New start time in ISO-8601 format with timezone (e.g. '2026-12-28T17:30:00+05:30').",
                },
            },
            "required": ["session_id", "new_datetime"],
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_coach",
        "description": (
            "Create an action task for the student's assigned guidance coach (e.g. mentor change, "
            "programme pause, billing/refund request, or urgent support). "
            "Use this when an action requires human coach intervention. "
            "Errors: forbidden (unauthorized student), invalid_request (missing/empty reason or summary)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Target student ID (e.g. 'ST009').",
                },
                "reason": {
                    "type": "string",
                    "description": "Short category/reason code (e.g. 'mentor_change', 'pause_request', 'billing').",
                },
                "summary": {
                    "type": "string",
                    "description": "Clear summary of the request and any preferences or context for the coach.",
                },
            },
            "required": ["student_id", "reason", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "log_feedback",
        "description": (
            "Record student or parent feedback or a complaint for a student's record. "
            "Errors: forbidden (unauthorized student), invalid_request (empty feedback text)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Target student ID (e.g. 'ST010').",
                },
                "text": {
                    "type": "string",
                    "description": "Non-empty feedback or complaint text.",
                },
            },
            "required": ["student_id", "text"],
            "additionalProperties": False,
        },
    },
]
