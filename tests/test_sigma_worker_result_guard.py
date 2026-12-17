"""Regression tests for worker result gating; no model or network required."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import sigma_openhands_worker_service as worker


class WorkerResultGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {
            "SIGMA_WORKER_ROOT": self.tmp.name,
            "SIGMA_WORKER_ALLOWED_REPOSITORIES": "M17z2025/ai-command-center",
            "SIGMA_WORKER_ALLOW_WRITE": "1",
        })
        env.start()
        self.addCleanup(env.stop)
        self.payload = {
            "repository": "M17z2025/ai-command-center",
            "mission_id": "test-158",
            "issue_number": 158,
            "objective": "Repair a reproduced defect",
        }
        self.run_command = self.mock("_run", return_value=subprocess.CompletedProcess([], 0, "", ""))
        self.mock("_git_env", return_value=({}, Path(self.tmp.name) / "unused"))
        self.mock("repository_context", return_value="bounded test context")
        self.agent = self.mock("_open_hands_edit", return_value={"status": "FINISHED", "events": 3})
        self.paths = self.mock("_working_tree_paths", return_value=((), ()))
        self.verify = self.mock("_verification_commands", return_value=["python -m unittest"])
        self.pr = self.mock("_github_pr")

    def mock(self, name, **kwargs):
        p = patch.object(worker, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def assert_no_git_writes(self):
        for call in self.run_command.call_args_list:
            args = call.args[0]
            self.assertFalse(args[:2] in (["git", "add"], ["git", "commit"], ["git", "push"]))
        self.pr.assert_not_called()

    def test_invalid_mission_id_rejected_before_workspace_operations(self):
        for value in ("nested/child", "../other", ".git-askpass.sh",
                      "a b", "a\\b", "a" * 129):
            with self.subTest(value=value):
                with self.assertRaisesRegex(worker.WorkerError, "Invalid mission_id"):
                    worker.run_mission(dict(self.payload, mission_id=value))
        self.run_command.assert_not_called()
        self.agent.assert_not_called()
        self.assert_no_git_writes()

    def test_repair_rejects_protected_and_invalid_branches_before_checkout(self):
        for branch in ("main", "master", "release/production", "sigma/../main",
                       "sigma/foo..bar", "sigma/foo.", "sigma/foo.LOCK",
                       "sigma/foo/bar", "sigma/-bad", "sigma/" + "a" * 102):
            with self.subTest(branch=branch):
                payload = dict(self.payload, existing_branch=branch,
                               pull_request_url="https://github.com/M17z2025/ai-command-center/pull/171")
                with self.assertRaisesRegex(worker.WorkerError, "Invalid repair branch"):
                    worker.run_mission(payload)
        self.run_command.assert_not_called()
        self.agent.assert_not_called()
        self.assert_no_git_writes()

    def test_repair_requires_both_branch_and_pull_request(self):
        for data in ({"existing_branch": "sigma/issue-158"}, {"pull_request_url": "https://github.com/M17z2025/ai-command-center/pull/171"}):
            with self.subTest(data=data):
                with self.assertRaisesRegex(worker.WorkerError, "must be supplied together"):
                    worker.run_mission(dict(self.payload, **data))
        self.run_command.assert_not_called()
        self.agent.assert_not_called()

    def test_repair_branch_validator_accepts_existing_sigma_branch(self):
        for branch in ("sigma/issue-158-abc123", "sigma/158-worker-result-guard"):
            worker._validate_repair_branch(branch)
        with self.assertRaises(worker.WorkerError):
            worker._validate_repair_branch("sigma/valid\n")

    def test_empty_edit_is_explicitly_blocked_before_verification(self):
        result = worker.run_mission(self.payload)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("failure_kind=no_source_changes", result["evidence"])
        self.assertEqual(result["tests_executed"], [])
        self.verify.assert_not_called()
        self.assert_no_git_writes()

    def test_agent_timeout_is_structured_blocker(self):
        self.agent.side_effect = TimeoutError()
        result = worker.run_mission(self.payload)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("failure_kind=agent_timeout", result["evidence"])
        self.paths.assert_not_called()
        self.verify.assert_not_called()
        self.assert_no_git_writes()

    def test_agent_subprocess_timeout_is_blocked(self):
        self.agent.side_effect = subprocess.TimeoutExpired('cmd', 1)
        result = worker.run_mission(self.payload)
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('failure_kind=agent_timeout', result['evidence'])
        self.paths.assert_not_called()
        self.verify.assert_not_called()
        self.assert_no_git_writes()

    def test_manifest_timeout_does_not_push(self):
        self.paths.return_value = (("src/app.py",), ())
        def fake_run(args, **kwargs):
            if args[0] == "bash":
                raise subprocess.TimeoutExpired(args, 1)
            return subprocess.CompletedProcess(args, 0, "", "")
        self.run_command.side_effect = fake_run
        result = worker.run_mission(self.payload)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("failure_kind=verification_timeout", result["evidence"])
        self.assertEqual(result["tests_executed"], ["python -m unittest"])
        self.assert_no_git_writes()

    def test_diff_gate_checks_head_including_staged_edits(self):
        self.paths.return_value = (("src/app.py",), ())
        def fake_run(args, **kwargs):
            if args[:3] == ["git", "diff", "--check"]:
                self.assertEqual(args, ["git", "diff", "--check", "HEAD"])
                return subprocess.CompletedProcess(args, 2, "", "trailing whitespace")
            return subprocess.CompletedProcess(args, 0, "", "")
        self.run_command.side_effect = fake_run
        result = worker.run_mission(self.payload)
        self.assertEqual(result["status"], "BLOCKED")
        self.verify.assert_not_called()
        self.assert_no_git_writes()


if __name__ == "__main__":
    unittest.main()
