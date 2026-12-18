import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app, store


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_before_each_test():
    res = client.post("/reset")
    assert res.status_code == 200
    yield
    client.post("/reset")


def call_tool(tool_name: str, caller_id: str, role: str, args: dict):
    res = client.post(
        f"/tools/{tool_name}",
        json={"caller_id": caller_id, "role": role, "args": args},
    )
    assert res.status_code == 200
    return res.json()


# ---------------------------------------------------------------------------
# 1. Sample Calls Contract & GET /tools
# ---------------------------------------------------------------------------

def test_get_tools_lists_all_eight_tools():
    res = client.get("/tools")
    assert res.status_code == 200
    tools = res.json()["tools"]
    names = {t["name"] for t in tools}
    assert names == {
        "list_students",
        "get_roadmap",
        "list_sessions",
        "get_progress",
        "search_faqs",
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    }
    for t in tools:
        assert len(t["description"]) > 40
        assert "type" in t["input_schema"]


def test_sample_calls_match_expected_responses():
    samples = json.loads((DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))
    for sample in samples:
        req = sample["request"]
        actual = call_tool(sample["tool"], req["caller_id"], req["role"], req["args"])
        expected = sample["response"]
        if sample["tool"] == "search_faqs":
            assert actual["ok"] is True
            assert actual["data"]["results"][0]["faq_id"] == expected["data"]["results"][0]["faq_id"]
        else:
            assert actual == expected, f"Mismatch for {sample['tool']}"


# ---------------------------------------------------------------------------
# 2. Privacy, RBAC & Field Redaction
# ---------------------------------------------------------------------------

def test_teen_cannot_access_another_teen():
    for tool, args in [
        ("get_roadmap", {"student_id": "ST002"}),
        ("list_sessions", {"student_id": "ST002"}),
        ("get_progress", {"student_id": "ST002"}),
        ("escalate_to_coach", {"student_id": "ST002", "reason": "help", "summary": "test"}),
        ("log_feedback", {"student_id": "ST002", "text": "test"}),
    ]:
        res = call_tool(tool, "ST001", "teen", args)
        assert res["ok"] is False
        assert res["error"]["code"] == "forbidden"


def test_parent_cannot_access_unlinked_student():
    res = call_tool("get_roadmap", "P001", "parent", {"student_id": "ST002"})
    assert res["ok"] is False
    assert res["error"]["code"] == "forbidden"


def test_coach_cannot_access_other_coach_student():
    # C01 is assigned ST001, not ST003 (assigned to C02)
    res = call_tool("list_sessions", "C01", "coach", {"student_id": "ST003"})
    assert res["ok"] is False
    assert res["error"]["code"] == "forbidden"


def test_spoofed_role_with_valid_id_is_rejected():
    res = call_tool("list_students", "P001", "coach", {})
    assert res["ok"] is False
    assert res["error"]["code"] == "forbidden"


def test_internal_fields_stripped_from_sessions_and_progress():
    sess_res = call_tool("list_sessions", "ST001", "teen", {"student_id": "ST001"})
    for s in sess_res["data"]["sessions"]:
        assert "internal_note" not in s
        assert "mentor_id" not in s
        assert "summary_for_family" not in s

    prog_res = call_tool("get_progress", "P012", "parent", {"student_id": "ST012"})
    for entry in prog_res["data"]["entries"]:
        assert "logged_by" not in entry


def test_internal_faqs_hidden_from_teen_and_parent_but_visible_to_coach():
    for caller_id, role in [("ST001", "teen"), ("P001", "parent")]:
        res = call_tool("search_faqs", caller_id, role, {"query": "retention discount escalation SLA"})
        assert res["ok"] is True
        faq_ids = {f["faq_id"] for f in res["data"]["results"]}
        assert "F020" not in faq_ids
        assert "F021" not in faq_ids

    coach_res = call_tool("search_faqs", "C01", "coach", {"query": "retention discount"})
    assert coach_res["ok"] is True
    assert coach_res["data"]["results"][0]["faq_id"] == "F020"


# ---------------------------------------------------------------------------
# 3. Temporal Logic (meta.json now = 2026-12-21T10:00:00+05:30)
# ---------------------------------------------------------------------------

def test_utc_session_s007_is_upcoming_in_ist():
    # S007 is 2026-12-21T06:00:00Z == 2026-12-21T11:30:00+05:30 (1.5h after now)
    upcoming = call_tool("list_sessions", "ST007", "teen", {"student_id": "ST007", "status": "upcoming"})
    upcoming_ids = [s["session_id"] for s in upcoming["data"]["sessions"]]
    assert "S007" in upcoming_ids

    past = call_tool("list_sessions", "ST007", "teen", {"student_id": "ST007", "status": "past"})
    past_ids = [s["session_id"] for s in past["data"]["sessions"]]
    assert "S007" not in past_ids


def test_stale_scheduled_past_session_s006_and_cancelled_s009():
    # S006 is 2026-12-15 but status='scheduled' in JSON
    up_st002 = call_tool("list_sessions", "ST002", "teen", {"student_id": "ST002", "status": "upcoming"})
    assert "S006" not in [s["session_id"] for s in up_st002["data"]["sessions"]]

    past_st002 = call_tool("list_sessions", "ST002", "teen", {"student_id": "ST002", "status": "past"})
    assert "S006" in [s["session_id"] for s in past_st002["data"]["sessions"]]

    # S009 is 2026-12-23 but status='cancelled'
    up_st004 = call_tool("list_sessions", "ST004", "teen", {"student_id": "ST004", "status": "upcoming"})
    assert "S009" not in [s["session_id"] for s in up_st004["data"]["sessions"]]


# ---------------------------------------------------------------------------
# 4. Reschedule Policy & Stateful Persistence / Reset
# ---------------------------------------------------------------------------

def test_reschedule_refuses_past_cancelled_and_under_12h_notice():
    # S006 is in the past
    r1 = call_tool("reschedule_session", "ST002", "teen", {"session_id": "S006", "new_datetime": "2026-12-27T17:00:00+05:30"})
    assert r1["ok"] is False and r1["error"]["code"] == "invalid_request"

    # S009 is cancelled
    r2 = call_tool("reschedule_session", "ST004", "teen", {"session_id": "S009", "new_datetime": "2026-12-27T17:00:00+05:30"})
    assert r2["ok"] is False and r2["error"]["code"] == "invalid_request"

    # S007 is only 1.5h away (< 12h notice)
    r3 = call_tool("reschedule_session", "ST007", "teen", {"session_id": "S007", "new_datetime": "2026-12-27T17:00:00+05:30"})
    assert r3["ok"] is False and r3["error"]["code"] == "invalid_request"


def test_reschedule_refuses_winter_break_and_monthly_limit():
    # Winter break: Dec 30 to Jan 3
    r_break = call_tool("reschedule_session", "P014", "parent", {"session_id": "S005", "new_datetime": "2026-12-31T17:30:00+05:30"})
    assert r_break["ok"] is False and r_break["error"]["code"] == "invalid_request"

    # Monthly limit: max 3 reschedules per student per month
    for dt in ["2026-12-26T15:00:00+05:30", "2026-12-27T15:00:00+05:30", "2026-12-28T15:00:00+05:30"]:
        ok_res = call_tool("reschedule_session", "P014", "parent", {"session_id": "S005", "new_datetime": dt})
        assert ok_res["ok"] is True

    fourth = call_tool("reschedule_session", "P014", "parent", {"session_id": "S005", "new_datetime": "2026-12-29T15:00:00+05:30"})
    assert fourth["ok"] is False and fourth["error"]["code"] == "invalid_request"


def test_reschedule_persists_in_reads_and_resets_cleanly():
    res = call_tool("reschedule_session", "P014", "parent", {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"})
    assert res["ok"] is True

    sessions = call_tool("list_sessions", "P014", "parent", {"student_id": "ST014", "status": "upcoming"})
    s005 = next(s for s in sessions["data"]["sessions"] if s["session_id"] == "S005")
    assert s005["start"] == "2026-12-28T17:30:00+05:30"
    assert store.log_path.exists()
    assert len(store.log_path.read_text(encoding="utf-8").strip().splitlines()) == 1

    # Reset restores original data and removes actions_log.jsonl
    client.post("/reset")
    assert not store.log_path.exists()
    sessions_after = call_tool("list_sessions", "P014", "parent", {"student_id": "ST014", "status": "upcoming"})
    s005_after = next(s for s in sessions_after["data"]["sessions"] if s["session_id"] == "S005")
    assert s005_after["start"] != "2026-12-28T17:30:00+05:30"


# ---------------------------------------------------------------------------
# 5. Messy Data, FAQ Recency & No-Guessing
# ---------------------------------------------------------------------------

def test_messy_student_name_and_missing_roadmap():
    # ST011 has leading whitespace and lowercase: " aarav khanna"
    c02_aaravs = call_tool("list_students", "C02", "coach", {"name": "Aarav"})
    names = [s["name"] for s in c02_aaravs["data"]["students"]]
    assert names == ["Aarav Mehta", "aarav khanna"]

    # ST015 joined recently and has no roadmap yet
    roadmap_res = call_tool("get_roadmap", "ST015", "teen", {"student_id": "ST015"})
    assert roadmap_res["ok"] is False
    assert roadmap_res["error"]["code"] == "not_found"


def test_faq_prefers_newer_policy_and_returns_empty_on_unrelated_query():
    resched = call_tool("search_faqs", "ST001", "teen", {"query": "how do I reschedule a session"})
    assert resched["data"]["results"][0]["faq_id"] == "F017"  # 2026-09-01 beats F002 (2025-08-10)

    refund = call_tool("search_faqs", "P001", "parent", {"query": "refund policy"})
    assert refund["data"]["results"][0]["faq_id"] == "F018"  # 2026-07-15 beats F003 (2025-06-01)

    unrelated = call_tool("search_faqs", "ST001", "teen", {"query": "cryptocurrency wallet setup"})
    assert unrelated["ok"] is True
    assert unrelated["data"]["results"] == []


# ---------------------------------------------------------------------------
# 6. Additional Edge Cases (Validation, Conflicts, Actions Log)
# ---------------------------------------------------------------------------

def test_malformed_request_returns_invalid_request_contract():
    res = client.post("/tools/list_students", json={"caller_id": "P001"})  # missing role
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "invalid_request"


def test_date_only_new_datetime_requests_clarification():
    res = call_tool("reschedule_session", "P014", "parent", {"session_id": "S005", "new_datetime": "2026-12-28"})
    assert res["ok"] is False
    assert res["error"]["code"] == "needs_clarification"


def test_reschedule_refuses_double_booking_conflict():
    # S001 for ST001 is at 2026-12-22T18:00:00+05:30; S016 for ST001 is at 2027-01-05T17:30:00+05:30
    res = call_tool("reschedule_session", "ST001", "teen", {"session_id": "S016", "new_datetime": "2026-12-22T18:15:00+05:30"})
    assert res["ok"] is False
    assert res["error"]["code"] == "invalid_request"


def test_progress_invalid_date_range_and_actions_log_sequence():
    bad_range = call_tool("get_progress", "P012", "parent", {"student_id": "ST012", "from": "2026-12-20", "to": "2026-11-01"})
    assert bad_range["ok"] is False
    assert bad_range["error"]["code"] == "invalid_request"

    esc = call_tool("escalate_to_coach", "P009", "parent", {"student_id": "ST009", "reason": "mentor_change", "summary": "Timing clash"})
    fb = call_tool("log_feedback", "ST010", "teen", {"student_id": "ST010", "text": "Great session"})
    assert esc["data"]["task"]["task_id"] == "T-0001"
    assert fb["data"]["feedback"]["feedback_id"] == "FB-0001"
    lines = store.log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
