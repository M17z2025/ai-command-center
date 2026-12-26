#!/usr/bin/env python3
"""Read-only diagnostic for the persistent Sigma portfolio runner."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys

KNOWN_STATUSES = frozenset({
    "RUNNING", "IDLE", "SKIPPED", "PLANNED", "FAILED", "BLOCKED",
    "WORKER_CHANGED", "CI_PENDING", "VERIFIED", "DONE", "REVIEW_BLOCKED",
    "SECURITY_BLOCKED", "COMPLETED", "DELIVERED", "PR_OPEN",
})
WORK_STAGES = frozenset({"PLANNING", "DISPATCHING", "DELIVERING", "FINALISING"})
KNOWN_STAGES = WORK_STAGES | {"DISCOVERING"}
FAILURE_STATUSES = frozenset({"FAILED", "BLOCKED", "REVIEW_BLOCKED", "SECURITY_BLOCKED", "UNKNOWN"})
SUCCESS_STATUSES = frozenset({"VERIFIED", "DONE", "COMPLETED", "DELIVERED"})


def _status(value: object) -> str:
    return value if isinstance(value, str) and value in KNOWN_STATUSES else "UNKNOWN"


def _stage(value: object) -> str | None:
    if value is None:
        return None
    return value if isinstance(value, str) and value in KNOWN_STAGES else "UNKNOWN"


def _utc(value: str) -> datetime:
    timestamp = datetime.fromisoformat(value)
    return timestamp.replace(tzinfo=timezone.utc) if timestamp.tzinfo is None else timestamp.astimezone(timezone.utc)


def inspect_database(database: str | Path, *, now: datetime | None = None) -> tuple[int, dict]:
    """Return exit status and an aggregate-only snapshot; never mutate SQLite."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    current = current.astimezone(timezone.utc)
    unavailable = {"status": "UNKNOWN", "stage": None, "evidence_age_seconds": None, "last_hour": {}}
    try:
        uri = Path(database).absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as conn:
            # Both reads share one consistent snapshot. Legacy databases may lack stage.
            conn.execute("BEGIN")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(runner_cycles)")}
            stage_column = "stage" if "stage" in columns else "NULL"
            row = conn.execute(
                f"SELECT created_at, heartbeat_at, completed_at, status, {stage_column} "
                "FROM runner_cycles ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return 1, unavailable
            created, heartbeat, completed, raw_status, raw_stage = row
            counters: Counter[str] = Counter()
            for key, count in conn.execute(
                "SELECT status, COUNT(*) FROM runner_cycles "
                "WHERE julianday(created_at) >= julianday(?) "
                "AND julianday(created_at) <= julianday(?) GROUP BY status",
                ((current - timedelta(hours=1)).isoformat(), current.isoformat()),
            ):
                counters[_status(key)] += count
        age = (current - _utc(completed or heartbeat or created)).total_seconds()
        status, stage = _status(raw_status), _stage(raw_stage)
        active_work = status == "RUNNING" and stage in WORK_STAGES
        completed_work = any(counters[state] for state in SUCCESS_STATUSES)
        sustained_idle = counters["IDLE"] >= 50 and not (active_work or completed_work)
        unhealthy = age < 0 or age > 600 or status in FAILURE_STATUSES or sustained_idle
        return int(unhealthy), {
            "status": status,
            "stage": stage,
            "evidence_age_seconds": int(age),
            "last_hour": dict(counters),
        }
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
        # Never emit exception messages or path/payload contents.
        return 1, unavailable


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or not args[0].strip():
        print(json.dumps({"status": "UNKNOWN", "stage": None, "evidence_age_seconds": None, "last_hour": {}}))
        return 1
    code, summary = inspect_database(args[0])
    print(json.dumps(summary, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
