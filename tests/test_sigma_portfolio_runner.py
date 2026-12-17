import json
from pathlib import Path
import tempfile
from datetime import datetime, timedelta, timezone
import unittest

from sigma_runtime.portfolio_runner import (
    GitHubClient,
    PortfolioRunner,
    RepositorySnapshot,
    RunnerStore,
    WorkItem,
    _issue_numbers_with_open_prs,
    _work_item,
)


class FakeOrchestrator:
    def run(self, prompt, **kwargs):
        requested = kwargs.get("requested_by")
        gate = {"sigma-delivery-supervisor": "code",
                "sigma-security-gatekeeper": "security"}.get(requested)
        if gate:
            return {"id": f"review-{gate}", "status": "COMPLETE", "prompt": prompt,
                    "final_output": json.dumps({"verdict": "PASS", "head_sha": "abc123", "gate": gate})}
        return {"id": "mission-1", "status": "COMPLETE", "prompt": prompt}


class FakeGitHub:
    allow_write = True

    def __init__(self):
        self.comments = []
        self.closed = []
        self.merges = []

    def pull_request(self, repository, number):
        return {"number": number, "head": {"sha": "abc123"}}

    def workflow_runs_for_head(self, repository, head_sha):
        return [{"id": 1, "head_sha": head_sha, "status": "completed", "conclusion": "success"}]

    def workflow_run_jobs(self, repository, run_id):
        return [{"id": 11, "name": "tests", "conclusion": "success", "steps": []}]

    def pull_request_files(self, repository, number):
        return [{"filename": "app.py", "status": "modified", "additions": 1, "deletions": 0, "patch": "+pass"}]

    def merge_pull_request(self, repository, number, expected_head_sha):
        self.merges.append((repository, number, expected_head_sha))
        return {"merged": True, "sha": "merge123", "message": "merged"}

    def comment_issue(self, repository, number, body):
        self.comments.append((repository, number, body))

    def close_issue(self, repository, number):
        self.closed.append((repository, number))


class FakeWorker:
    def dispatch(self, payload):
        return {
            "status": "CHANGED",
            "evidence": ["worker-proof"],
            "branch": "sigma/issue-7",
            "pull_request_url": "https://github.com/owner/repo/pull/8",
        }


class PortfolioRunnerTests(unittest.TestCase):
    def test_store_connection_closes_after_commit_and_rollback(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runner.db")
            with store._connect() as conn:
                conn.execute("CREATE TABLE closure_probe (value INTEGER)")
                conn.execute("INSERT INTO closure_probe VALUES (1)")
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")
            with self.assertRaises(ValueError):
                with store._connect() as failed:
                    failed.execute("INSERT INTO closure_probe VALUES (2)")
                    raise ValueError("rollback")
            with self.assertRaises(sqlite3.ProgrammingError):
                failed.execute("SELECT 1")
            with store._connect() as check:
                self.assertEqual([row[0] for row in check.execute("SELECT value FROM closure_probe")], [1])

    def test_read_only_client_refuses_write_before_network(self):
        client = GitHubClient(token=None, allow_write=False)
        with self.assertRaises(PermissionError):
            client.request("POST", "/repos/a/b/issues", payload={"title": "x"})

    def test_selection_skips_blocked_and_contract_gaps(self):
        blocked = WorkItem(
            "a/blocked", 1, "Blocked", "owner action", 0, (), False, ("blocked",)
        )
        executable = WorkItem(
            "b/ready", 2, "Do work", "acceptance criteria", 1, (), True, ()
        )
        snaps = [
            RepositorySnapshot(
                "A", "a/blocked", "active", "product",
                accessible=True, default_branch="main",
                manifest_present=True, status_present=True,
                work_items=[blocked],
            ),
            RepositorySnapshot(
                "B", "b/ready", "active", "product",
                accessible=True, default_branch="main",
                manifest_present=True, status_present=True,
                work_items=[executable],
            ),
        ]
        self.assertEqual(PortfolioRunner.select(snaps), executable)


    def test_code_ready_label_is_required_only_when_flag_enabled(self):
        from unittest.mock import patch
        issue = {"number": 128, "title": "[P0] Implement proof",
                 "body": "Edit code and tests", "labels": []}
        with patch.dict("os.environ", {"SIGMA_RUNNER_REQUIRE_READY_LABEL": "1"}):
            self.assertEqual(_work_item("owner/repo", issue).state, "NOT_CODE_READY")
            issue["labels"] = [{"name": "sigma:ready-for-code"}]
            self.assertTrue(_work_item("owner/repo", issue).executable)
        with patch.dict("os.environ", {"SIGMA_RUNNER_REQUIRE_READY_LABEL": "0"}):
            issue["labels"] = []
            self.assertTrue(_work_item("owner/repo", issue).executable)

    def test_governance_issue_label_is_not_executable(self):
        item = _work_item(
            "owner/repo",
            {
                "number": 19,
                "title": "[P0] Portfolio delivery policy",
                "body": "The development team must adopt these user journey rules.",
                "labels": [{"name": "sigma:non-executable"}],
            },
        )
        self.assertFalse(item.executable)
        self.assertEqual(item.state, "NON_EXECUTABLE")

    def test_discovery_does_not_dispatch_uncommissioned_repositories(self):
        runner = PortfolioRunner(FakeGitHub(), FakeOrchestrator(), None)
        runner.registry_path = Path("unused")
        import sigma_runtime.portfolio_runner as source
        original = source.load_registry
        try:
            source.load_registry = lambda _: [
                {"name": "Live", "repository": "owner/live", "lifecycle": "active", "category": "app"},
                {"name": "Catalogue", "repository": "owner/catalogue", "lifecycle": "discovered", "category": "app"},
            ]
            runner._discover_one = lambda p: p["repository"]
            self.assertEqual(runner.discover(), ["owner/live"])
        finally:
            source.load_registry = original

    def test_repeated_blocked_issue_is_quarantined_but_other_work_proceeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            bad = WorkItem("owner/repo", 19, "Policy", "governance", 0, (), True, ())
            good = WorkItem("owner/repo", 128, "Add proof", "edit source and run tests", 0, (), True, ())
            snap = RepositorySnapshot(
                "Repo", "owner/repo", "active", "control-plane",
                accessible=True, default_branch="main",
                manifest_present=True, status_present=True,
                work_items=[bad, good],
            )

            class NoChangeWorker:
                def dispatch(self, payload):
                    return {"status": "BLOCKED", "unresolved_failures": ["OpenHands produced no repository changes"]}

            runner = PortfolioRunner(
                FakeGitHub(), FakeOrchestrator(), store, worker=NoChangeWorker()
            )
            runner.discover = lambda: [snap]
            first = runner.cycle(trigger="test", execute=True)
            second = runner.cycle(trigger="test", execute=True)
            self.assertEqual([first["selected"]["issue_number"], second["selected"]["issue_number"]], [19, 19])
            self.assertEqual(store.recently_blocked_issues(), {("owner/repo", 19)})
            third = runner.cycle(trigger="test", execute=True)
            self.assertEqual(third["selected"]["issue_number"], 128)
            self.assertNotIn(("owner/repo", 128), store.recently_blocked_issues())
            self.assertIsNone(store.active_lease())

    def test_worker_exception_records_selected_issue_for_cooldown(self):
        class TimeoutWorker:
            def dispatch(self, payload):
                raise TimeoutError("synthetic worker deadline exceeded")

        item = WorkItem("owner/repo", 128, "Write proof", "Create file", 0, (), True)
        snap = RepositorySnapshot(
            "Repo", "owner/repo", "active", "control-plane",
            accessible=True, default_branch="main",
            manifest_present=True, status_present=True,
            work_items=[item],
        )
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            runner = PortfolioRunner(
                FakeGitHub(), FakeOrchestrator(), store, worker=TimeoutWorker()
            )
            runner.discover = lambda: [snap]
            for _ in range(2):
                with self.assertRaises(TimeoutError):
                    runner.cycle(trigger="test", execute=True)
            latest = store.list(limit=1)[0]
            self.assertEqual(latest["status"], "FAILED")
            self.assertEqual(latest["selected_repository"], "owner/repo")
            self.assertEqual(latest["selected_issue"], 128)
            self.assertEqual(store.recently_blocked_issues(), {("owner/repo", 128)})
            self.assertIsNone(store.active_lease())
            self.assertEqual(
                runner.cycle(trigger="test", execute=True)["state"],
                "NO_EXECUTABLE_WORK",
            )

    def test_cooldown_only_tracks_blocked_issues_in_recent_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runner.db")
            for _ in range(2):
                cycle = store.start("test")
                store.finish(cycle, "BLOCKED", {"state": "BLOCKED"},
                             repository="owner/repo", issue_number=19)
            self.assertEqual(store.recently_blocked_issues(), {("owner/repo", 19)})
            self.assertEqual(store.recently_blocked_issues(attempts=3), set())
            with store._connect() as conn:
                conn.execute(
                    "UPDATE runner_cycles SET created_at=? WHERE selected_issue=19",
                    ((datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),),
                )
            self.assertEqual(store.recently_blocked_issues(), set())

    def test_issue_lifecycle_labels_fail_closed(self):
        source_complete = _work_item(
            "owner/repo",
            {
                "number": 10,
                "title": "Already implemented",
                "body": "historical work",
                "labels": [{"name": "source-complete"}],
            },
        )
        owner_blocked = _work_item(
            "owner/repo",
            {
                "number": 11,
                "title": "Needs owner",
                "body": "waiting",
                "labels": [{"name": "blocked-owner"}],
            },
        )
        self.assertFalse(source_complete.executable)
        self.assertEqual(source_complete.state, "SOURCE_COMPLETE")
        self.assertFalse(owner_blocked.executable)
        self.assertEqual(owner_blocked.state, "BLOCKED_OWNER")

    def test_open_pr_issue_reference_is_detected(self):
        pulls = [
            {
                "title": "Sigma worker: implement feature",
                "body": "Automated change. Issue: #17",
            },
            {
                "title": "Fixes #21",
                "body": "",
            },
        ]
        self.assertEqual(_issue_numbers_with_open_prs(pulls), {17, 21})

    def test_runner_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            cid = store.start("test")
            store.finish(cid, "PLANNED", {"state": "PLANNED"})
            self.assertEqual(store.get(cid)["status"], "PLANNED")
            self.assertEqual(store.list()[0]["payload"]["state"], "PLANNED")

    def test_cycle_plans_without_worker_execution(self):
        selected = WorkItem(
            "owner/repo", 7, "Implement feature", "criteria", 1, (), True, ()
        )
        snap = RepositorySnapshot(
            "Repo", "owner/repo", "active", "product",
            accessible=True, default_branch="main",
            manifest_present=True, status_present=True,
            work_items=[selected],
        )
        with tempfile.TemporaryDirectory() as tmp:
            runner = PortfolioRunner(
                FakeGitHub(),
                FakeOrchestrator(),
                RunnerStore(Path(tmp) / "runtime.db"),
            )
            runner.discover = lambda: [snap]
            result = runner.cycle(trigger="test", execute=False)
            self.assertEqual(result["state"], "PLANNED")
            self.assertEqual(result["mission_id"], "mission-1")

    def test_cycle_blocks_if_execution_requested_without_worker(self):
        selected = WorkItem(
            "owner/repo", 7, "Implement feature", "criteria", 1, (), True, ()
        )
        snap = RepositorySnapshot(
            "Repo", "owner/repo", "active", "product",
            accessible=True, default_branch="main",
            manifest_present=True, status_present=True,
            work_items=[selected],
        )
        with tempfile.TemporaryDirectory() as tmp:
            runner = PortfolioRunner(
                FakeGitHub(),
                FakeOrchestrator(),
                RunnerStore(Path(tmp) / "runtime.db"),
            )
            runner.discover = lambda: [snap]
            result = runner.cycle(trigger="test", execute=True)
            self.assertEqual(result["state"], "BLOCKED")
            self.assertIn("worker", result["blocker"].lower())

    def test_worker_claim_without_repository_evidence_is_rejected(self):
        class WeakWorker:
            def dispatch(self, payload):
                return {"status": "CHANGED"}

        selected = WorkItem(
            "owner/repo", 7, "Implement feature", "criteria", 1, (), True, ()
        )
        snap = RepositorySnapshot(
            "Repo", "owner/repo", "active", "product",
            accessible=True, default_branch="main",
            manifest_present=True, status_present=True,
            work_items=[selected],
        )
        with tempfile.TemporaryDirectory() as tmp:
            runner = PortfolioRunner(
                FakeGitHub(),
                FakeOrchestrator(),
                RunnerStore(Path(tmp) / "runtime.db"),
                worker=WeakWorker(),
            )
            runner.discover = lambda: [snap]
            result = runner.cycle(trigger="test", execute=True)
            self.assertEqual(result["state"], "BLOCKED")
            self.assertIn("runner_rejection", result["worker"])

    def test_worker_pr_completes_delivery_after_independent_gates(self):
        selected = WorkItem(
            "owner/repo", 7, "Implement feature", "criteria", 1, (), True, ()
        )
        snap = RepositorySnapshot(
            "Repo", "owner/repo", "active", "product",
            accessible=True, default_branch="main",
            manifest_present=True, status_present=True,
            work_items=[selected],
        )
        with tempfile.TemporaryDirectory() as tmp:
            runner = PortfolioRunner(
                FakeGitHub(),
                FakeOrchestrator(),
                RunnerStore(Path(tmp) / "runtime.db"),
                worker=FakeWorker(),
            )
            runner.discover = lambda: [snap]
            result = runner.cycle(trigger="test", execute=True)
            self.assertEqual(result["state"], "DONE")
            self.assertEqual(result["next_gate"], "next executable portfolio task")
            self.assertEqual(result["delivery"]["head_sha"], "abc123")
            self.assertEqual(result["delivery"]["merge_sha"], "merge123")

    def test_second_cycle_is_skipped_when_lease_is_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            self.assertTrue(store.acquire_lease("active-cycle", 1800))
            runner = PortfolioRunner(
                FakeGitHub(),
                FakeOrchestrator(),
                store,
            )
            result = runner.cycle(trigger="test", execute=False)
            self.assertEqual(result["state"], "SKIPPED")
            self.assertEqual(
                result["active_lease"]["owner_id"],
                "active-cycle",
            )

    def test_stale_running_cycle_is_marked_stale_and_lock_released(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            cid = store.start("test")
            self.assertTrue(store.acquire_lease(cid, 1800))
            old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
            with store._connect() as conn:
                conn.execute(
                    "UPDATE runner_cycles SET heartbeat_at=? WHERE id=?",
                    (old, cid),
                )
            stale = store.mark_stale_running(1800)
            self.assertEqual(stale, [cid])
            self.assertEqual(store.get(cid)["status"], "STALE")
            self.assertIsNone(store.active_lease())

    def test_fresh_running_cycle_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            cid = store.start("test")
            self.assertTrue(store.acquire_lease(cid, 1800))
            stale = store.mark_stale_running(1800)
            self.assertEqual(stale, [])
            self.assertEqual(store.get(cid)["status"], "RUNNING")
            self.assertEqual(store.active_lease()["owner_id"], cid)

    def test_lease_is_released_after_successful_cycle(self):
        selected = WorkItem(
            "owner/repo", 7, "Implement feature", "criteria", 1, (), True, ()
        )
        snap = RepositorySnapshot(
            "Repo", "owner/repo", "active", "product",
            accessible=True, default_branch="main",
            manifest_present=True, status_present=True,
            work_items=[selected],
        )
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            runner = PortfolioRunner(
                FakeGitHub(),
                FakeOrchestrator(),
                store,
            )
            runner.discover = lambda: [snap]
            result = runner.cycle(trigger="test", execute=False)
            self.assertEqual(result["state"], "PLANNED")
            self.assertIsNone(store.active_lease())

    def test_lease_is_released_after_failed_cycle(self):
        class FailingOrchestrator:
            def run(self, prompt, **kwargs):
                raise RuntimeError("boom")

        selected = WorkItem(
            "owner/repo", 7, "Implement feature", "criteria", 1, (), True, ()
        )
        snap = RepositorySnapshot(
            "Repo", "owner/repo", "active", "product",
            accessible=True, default_branch="main",
            manifest_present=True, status_present=True,
            work_items=[selected],
        )
        with tempfile.TemporaryDirectory() as tmp:
            store = RunnerStore(Path(tmp) / "runtime.db")
            runner = PortfolioRunner(
                FakeGitHub(),
                FailingOrchestrator(),
                store,
            )
            runner.discover = lambda: [snap]
            with self.assertRaises(RuntimeError):
                runner.cycle(trigger="test", execute=False)
            self.assertIsNone(store.active_lease())
            self.assertEqual(store.list()[0]["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
