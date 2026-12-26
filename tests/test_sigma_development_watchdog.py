import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from scripts.sigma_development_watchdog import inspect_database

NOW = datetime(2026, 12, 26, 17, 0, tzinfo=timezone.utc)
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sigma_development_watchdog.py"


class DevelopmentWatchdogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "runner #? data.db"
        self.make_database(self.db)

    def make_database(self, path, *, stage=True):
        with sqlite3.connect(path) as conn:
            conn.execute(
                "CREATE TABLE runner_cycles (id INTEGER PRIMARY KEY, created_at TEXT, "
                "heartbeat_at TEXT, completed_at TEXT, status TEXT, payload_json TEXT"
                + (", stage TEXT)" if stage else ")")
            )

    def add(self, status, stage="DISCOVERING", *, seconds_ago=10, stale=False, completed=False, path=None, legacy=False):
        path = self.db if path is None else path
        created = NOW - timedelta(seconds=seconds_ago)
        heartbeat = created - timedelta(seconds=700) if stale else created
        fields = (created.isoformat(), heartbeat.isoformat(), created.isoformat() if completed else None,
                  status, "private-payload-sentinel")
        with sqlite3.connect(path) as conn:
            if legacy:
                conn.execute("INSERT INTO runner_cycles (created_at,heartbeat_at,completed_at,status,payload_json) VALUES(?,?,?,?,?)", fields)
            else:
                conn.execute("INSERT INTO runner_cycles (created_at,heartbeat_at,completed_at,status,payload_json,stage) VALUES(?,?,?,?,?,?)", (*fields, stage))

    def idle(self, count):
        for i in range(count):
            self.add("IDLE", seconds_ago=(i+1)*60, completed=True)

    def inspect(self):
        return inspect_database(self.db, now=NOW)

    def test_discovery_cannot_mask_59_idle_cycles(self):
        self.idle(59)
        self.add("RUNNING")
        code, summary = self.inspect()
        self.assertEqual(code, 1)
        self.assertEqual(summary["last_hour"], {"IDLE": 59, "RUNNING": 1})
        self.assertEqual(summary["stage"], "DISCOVERING")

    def test_sustained_idle(self):
        self.idle(60)
        self.assertEqual(self.inspect()[0], 1)

    def test_active_planning(self):
        self.idle(59)
        self.add("RUNNING", "PLANNING")
        self.assertEqual(self.inspect()[0], 0)

    def test_stale_heartbeat(self):
        self.add("RUNNING", "DISPATCHING", stale=True)
        self.assertEqual(self.inspect()[0], 1)

    def test_failed(self):
        self.add("FAILED", completed=True)
        self.assertEqual(self.inspect()[0], 1)

    def test_missing_and_empty(self):
        missing = self.db.with_name("missing.db")
        self.assertEqual(inspect_database(missing, now=NOW)[0], 1)
        self.assertFalse(missing.exists())
        self.assertEqual(self.inspect()[0], 1)

    def test_legacy_schema_does_not_count_unknown_stage_as_work(self):
        legacy = self.db.with_name("legacy.db")
        self.make_database(legacy, stage=False)
        for i in range(59):
            self.add("IDLE", seconds_ago=(i+1)*60, completed=True, path=legacy, legacy=True)
        self.add("RUNNING", path=legacy, legacy=True)
        code, summary = inspect_database(legacy, now=NOW)
        self.assertEqual(code, 1)
        self.assertIsNone(summary["stage"])

    def test_recent_verified_work_does_not_count_as_stall(self):
        self.idle(59)
        self.add("DONE", "FINALISING", seconds_ago=30, completed=True)
        self.add("RUNNING")
        self.assertEqual(self.inspect()[0], 0)

    def test_cli_safe_json_and_database_unchanged(self):
        self.add("RUNNING", "PLANNING")
        with sqlite3.connect(self.db) as conn:
            stamp = datetime.now(timezone.utc).isoformat()
            conn.execute("UPDATE runner_cycles SET created_at=?, heartbeat_at=?", (stamp, stamp))
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.db)], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(set(summary), {"status", "stage", "evidence_age_seconds", "last_hour"})
        self.assertNotIn("private-payload-sentinel", result.stdout)
        self.assertNotIn(str(self.db), result.stdout)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), before)
        self.assertFalse(Path(str(self.db) + "-wal").exists())

    def test_unknown_fields_not_disclosed(self):
        self.add("private-status-sentinel", "private-stage-sentinel")
        code, summary = self.inspect()
        self.assertEqual(code, 1)
        self.assertEqual(summary["status"], "UNKNOWN")
        self.assertEqual(summary["stage"], "UNKNOWN")
        self.assertNotIn("private-", json.dumps(summary))


if __name__ == "__main__":
    unittest.main()
