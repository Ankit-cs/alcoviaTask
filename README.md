# Alcovia Assistant Tool Layer

Deterministic HTTP tool service for the Alcovia AI assistant, enforcing role-based privacy, operational policies, and messy-data hygiene in code.

## Live Demo

- **Base URL:** https://alcovia-u6wp.onrender.com
- **Interactive API Docs (Swagger UI):** https://alcovia-u6wp.onrender.com/docs
- **Tool Schemas:** `GET https://alcovia-u6wp.onrender.com/tools`

## How to Run Locally

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Run the test suite (**19 tests**):

```bash
python -m pytest -v
```

## Data Audit Findings (`data/`)

1. **Mixed timezones in `sessions.json`:** `meta.json` sets `now` to `2026-12-21T10:00:00+05:30` (IST), while `S007` (`2026-12-21T06:00:00Z`) and `S008` (`2026-12-20T12:30:00Z`) are in UTC. String comparison misclassifies `S007` as past, whereas it is `11:30 IST` (upcoming, 1.5h away).
2. **Stale session statuses:** `S006` (`2026-12-15`) is in the past but still marked `"scheduled"`; `S009` (`2026-12-23`) is in the future but `"cancelled"`.
3. **Internal-only fields:** `sessions.json` contains `internal_note` and `mentor_id`; `progress_logs.json` contains `logged_by`; `students.json` contains `phone` and `joined_on`. These are stripped from family-facing responses.
4. **Superseded & internal FAQs (`faqs.json`):** `F017` (`2026-09-01`: 12h notice, 3/month) supersedes `F002` (`2025-08-10`); `F018` (`2026-07-15`) supersedes `F003` (`2025-06-01`); `F020` and `F021` have `audience: "internal"`.
5. **Policy rules embedded in FAQs:** `F016` blocks sessions during winter break (`2026-12-30` to `2027-01-03`), and `F017` requires >= 12 hours' notice and max 3 reschedules/month.
6. **Missing & messy records:** `ST015` (joined `2026-12-14`) has no roadmap or progress logs yet; `ST011` has `" aarav khanna"` (leading space + lowercase); `ST013` has `"status": "paused"`.

## Architecture & Key Decisions

- **Single authorization gate (`app/authz.py`):** Authenticates `(caller_id, role)` against `students.json`, `parents.json`, or `coaches.json` and enforces student linkage before any read or write. Unauthorized access returns `forbidden`; internal FAQs are hidden from `teen`/`parent`.
- **Unified error contract (`app/main.py`):** Both `ToolError` and malformed-payload `RequestValidationError` return `{"ok": false, "error": {"code": ..., "message": ...}}`.
- **Deterministic clock (`app/store.py`):** All timestamps normalize to `Asia/Kolkata` and compare against `meta.json`'s `now` (never system clock).
- **Session & reschedule guardrails (`app/tools.py`):** `upcoming` requires `start >= now` and `status == "scheduled"`; `reschedule_session` rejects past/cancelled sessions, < 12h notice, date-only `new_datetime` (`needs_clarification`), winter break dates, > 3 reschedules/month, and student/mentor overlaps.
- **Missing roadmap (`ST015`):** `get_roadmap` returns `not_found` rather than fabricating an empty roadmap.
- **State & reset:** In-memory `deepcopy` store; `POST /reset` restores the original dataset and clears `actions_log.jsonl`.
