import sqlite3
import tempfile
import unittest
from pathlib import Path

from sigma_runtime.store import MissionStore
from sigma_runtime.portfolio_runner import RunnerStore


class SQLiteLifecycleTests(unittest.TestCase):
    def test_commit_rollback_and_close(self):
        for cls in (MissionStore, RunnerStore):
            with self.subTest(store=cls.__name__), tempfile.TemporaryDirectory() as tmp:
                store = cls(Path(tmp) / "test.db")
                with store._connect() as conn:
                    conn.execute("CREATE TABLE lifecycle_probe (value INTEGER)")
                    conn.execute("INSERT INTO lifecycle_probe VALUES (1)")
                with self.assertRaises(sqlite3.ProgrammingError):
                    conn.execute("SELECT 1")
                with self.assertRaises(ValueError):
                    with store._connect() as failed:
                        failed.execute("INSERT INTO lifecycle_probe VALUES (2)")
                        raise ValueError("rollback")
                with self.assertRaises(sqlite3.ProgrammingError):
                    failed.execute("SELECT 1")
                with store._connect() as check:
                    self.assertEqual([r[0] for r in check.execute("SELECT value FROM lifecycle_probe")], [1])
