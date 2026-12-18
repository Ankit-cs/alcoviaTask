import copy
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ACTIONS_LOG_PATH = BASE_DIR / "actions_log.jsonl"


class DataStore:
    """In-memory operational store with deterministic clock and reset support."""

    def __init__(self, data_dir: Path = DATA_DIR, log_path: Path = ACTIONS_LOG_PATH) -> None:
        self.data_dir = data_dir
        self.log_path = log_path
        self._initial_data: dict[str, Any] = {}
        self._load_initial_files()
        self.reset()

    def _load_initial_files(self) -> None:
        files = [
            "meta.json",
            "students.json",
            "parents.json",
            "coaches.json",
            "roadmaps.json",
            "sessions.json",
            "progress_logs.json",
            "faqs.json",
        ]
        for filename in files:
            path = self.data_dir / filename
            self._initial_data[filename] = json.loads(path.read_text(encoding="utf-8"))

    def reset(self) -> None:
        """Restore initial dataset in memory and clear actions_log.jsonl."""
        meta = copy.deepcopy(self._initial_data["meta.json"])
        self.tz = ZoneInfo(meta.get("timezone", "Asia/Kolkata"))
        self.now = self.parse_datetime(meta["now"])

        self.students: list[dict[str, Any]] = copy.deepcopy(self._initial_data["students.json"])
        self.parents: list[dict[str, Any]] = copy.deepcopy(self._initial_data["parents.json"])
        self.coaches: list[dict[str, Any]] = copy.deepcopy(self._initial_data["coaches.json"])
        self.roadmaps: list[dict[str, Any]] = copy.deepcopy(self._initial_data["roadmaps.json"])
        self.sessions: list[dict[str, Any]] = copy.deepcopy(self._initial_data["sessions.json"])
        self.progress_logs: list[dict[str, Any]] = copy.deepcopy(self._initial_data["progress_logs.json"])
        self.faqs: list[dict[str, Any]] = copy.deepcopy(self._initial_data["faqs.json"])

        self.students_by_id = {s["student_id"]: s for s in self.students}
        self.parents_by_id = {p["parent_id"]: p for p in self.parents}
        self.coaches_by_id = {c["coach_id"]: c for c in self.coaches}
        self.roadmaps_by_student = {r["student_id"]: r for r in self.roadmaps}
        self.sessions_by_id = {s["session_id"]: s for s in self.sessions}

        self._task_seq = 0
        self._feedback_seq = 0
        self.reschedules_per_student_month: dict[tuple[str, str], int] = defaultdict(int)

        if self.log_path.exists():
            self.log_path.unlink()

    def parse_datetime(self, value: str) -> datetime:
        """Parse an ISO-8601 datetime string into a timezone-aware datetime in store timezone."""
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Empty datetime string")
        normalized = value.strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=self.tz)
        return dt.astimezone(self.tz)

    def next_task_id(self) -> str:
        self._task_seq += 1
        return f"T-{self._task_seq:04d}"

    def next_feedback_id(self) -> str:
        self._feedback_seq += 1
        return f"FB-{self._feedback_seq:04d}"

    def append_action(self, record: dict[str, Any]) -> None:
        entry = {"timestamp": self.now.isoformat(), **record}
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
