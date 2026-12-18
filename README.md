# Alcovia Assistant Tool Layer

HTTP tool service for the Alcovia AI assistant, enforcing role-based access control, data hygiene, and operational policies in code.

## How to Run

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Run tests:

```bash
python -m pytest -v
```

## What We Found in `data/`

1. **Mixed timezones in `sessions.json`:** `meta.json` sets `now` to `2026-12-21T10:00:00+05:30` (IST), while `S007` (`2026-12-21T06:00:00Z`) and `S008` (`2026-12-20T12:30:00Z`) are in UTC. String comparison misclassifies `S007` as past when it is actually `11:30 IST` (upcoming, 1.5h away).
2. **Stale session statuses:** `S006` (`2026-12-15`) is in the past but still marked `"scheduled"`, and `S009` (`2026-12-23`) is in the future but `"cancelled"`.
3. **Internal-only fields:** `sessions.json` contains `internal_note` and `mentor_id`; `progress_logs.json` contains `logged_by`; `students.json` contains `phone` and `joined_on`. None of these belong in family-facing responses.
4. **Conflicting & internal FAQs (`faqs.json`):** `F017` (2026-09-01: 12h notice, 3/month) supersedes `F002` (2025-08-10), `F018` (2026-07-15) supersedes `F003` (2025-06-01), and `F020`/`F021` have `audience: "internal"`.
5. **Policy rules in FAQs:** `F016` specifies no sessions during winter break (`2026-12-30` to `2027-01-03`), and `F017` requires >= 12h notice and max 3 reschedules/month.
6. **Missing & messy records:** `ST015` (joined `2026-12-14`) has no roadmap or progress logs yet; `ST011` has `" aarav khanna"` (leading space + lowercase); `ST013` is `"paused"`.

## Key Decisions & Assumptions

- **Single authorization gate (`app/authz.py`):** Every tool authenticates `(caller_id, role)` against `students.json`, `parents.json`, or `coaches.json` and checks student linkage before reading or mutating data. Unauthorized access always returns `forbidden`.
- **Clock & timezone normalization (`app/store.py`):** All timestamps are parsed into `Asia/Kolkata` and compared against `meta.json`'s `now`. System clock is never used.
- **Upcoming vs. past sessions:** `upcoming` requires `start >= now` and `status == "scheduled"`; `past` returns `start < now` (capturing `S006`); omitting `status` returns all sessions (including cancelled `S009`).
- **Missing roadmap (`ST015`):** `get_roadmap` returns `not_found` rather than fabricating an empty roadmap.
- **Reschedule guardrails:** `reschedule_session` rejects past or non-scheduled sessions, < 12h notice on either the existing or new time, winter break dates, > 3 reschedules/month per student, and student/mentor time overlaps.
- **In-memory store + `POST /reset`:** Data is deep-copied on load; `POST /reset` restores the original dataset and deletes `actions_log.jsonl`.
