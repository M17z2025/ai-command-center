import json
import unittest

from sigma_runtime.delivery_supervisor import DeliverySupervisor, _review_passed


class FakeGitHub:
    allow_write = True

    def __init__(self, runs_sequence):
        self.runs_sequence = list(runs_sequence)
        self.run_calls = 0
        self.merged = []
        self.comments = []
        self.closed = []

    def pull_request(self, repository, number):
        return {"number": number, "head": {"sha": "head123"}}

    def workflow_runs_for_head(self, repository, head_sha):
        index = min(self.run_calls, len(self.runs_sequence) - 1)
        self.run_calls += 1
        return list(self.runs_sequence[index])

    def workflow_run_jobs(self, repository, run_id):
        if run_id == 2:
            return [{
                "id": 22,
                "name": "tests",
                "conclusion": "failure",
                "steps": [
                    {"name": "unit tests", "conclusion": "failure"}
                ],
            }]
        return []

    def pull_request_files(self, repository, number):
        return [{
            "filename": "sigma_runtime/example.py",
            "status": "modified",
            "additions": 2,
            "deletions": 1,
            "patch": "@@ -1 +1 @@\n-old\n+new",
        }]

    def merge_pull_request(self, repository, number, expected_head_sha):
        self.merged.append((repository, number, expected_head_sha))
        return {"merged": True, "sha": "merge123", "message": "merged"}

    def comment_issue(self, repository, number, body):
        self.comments.append((repository, number, body))

    def close_issue(self, repository, number):
        self.closed.append((repository, number))


class FakeWorker:
    def __init__(self):
        self.payloads = []

    def dispatch(self, payload):
        self.payloads.append(payload)
        return {
            "status": "TESTED",
            "branch": "sigma/issue-7",
            "pull_request_url": "https://github.com/owner/repo/pull/8",
        }


class FakeOrchestrator:
    def __init__(self, statuses=None):
        self.statuses = list(statuses or ["COMPLETE", "COMPLETE"])
        self.calls = []

    def run(self, prompt, **kwargs):
        self.calls.append((prompt, kwargs))
        status = self.statuses.pop(0)
        gate = "security" if kwargs["requested_by"] == "sigma-security-gatekeeper" else "code"
        return {
            "id": f"review-{len(self.calls)}",
            "status": status,
            "final_output": json.dumps({"verdict": "PASS", "head_sha": "head123", "gate": gate}),
        }


class DeliverySupervisorTests(unittest.TestCase):
    def test_green_pr_is_reviewed_secured_merged_and_closed(self):
        success = [{
            "id": 1,
            "name": "tests",
            "status": "completed",
            "conclusion": "success",
            "head_sha": "head123",
        }]
        github = FakeGitHub([success])
        delivery = DeliverySupervisor(
            github,
            FakeWorker(),
            FakeOrchestrator(),
            poll_seconds=0,
            ci_timeout_seconds=1,
        )
        result = delivery.finish(
            repository="owner/repo",
            issue_number=7,
            mission_id="mission-1",
            objective="Fix feature",
            issue_body="Acceptance criteria",
            worker_result={
                "status": "TESTED",
                "branch": "sigma/issue-7",
                "pull_request_url": "https://github.com/owner/repo/pull/8",
            },
        )
        self.assertEqual(result.state, "DONE")
        self.assertEqual(result.merge_sha, "merge123")
        self.assertEqual(github.closed, [("owner/repo", 7)])
        self.assertEqual(len(github.comments), 1)

    def test_failed_ci_dispatches_bounded_same_pr_repair(self):
        failed = [{
            "id": 2,
            "name": "tests",
            "status": "completed",
            "conclusion": "failure",
            "head_sha": "head123",
        }]
        success = [{
            "id": 3,
            "name": "tests",
            "status": "completed",
            "conclusion": "success",
            "head_sha": "head123",
        }]
        worker = FakeWorker()
        delivery = DeliverySupervisor(
            FakeGitHub([failed, success]),
            worker,
            FakeOrchestrator(),
            poll_seconds=0,
            ci_timeout_seconds=1,
            max_repairs=2,
        )
        result = delivery.finish(
            repository="owner/repo",
            issue_number=7,
            mission_id="mission-1",
            objective="Fix feature",
            issue_body="Acceptance criteria",
            worker_result={
                "status": "TESTED",
                "branch": "sigma/issue-7",
                "pull_request_url": "https://github.com/owner/repo/pull/8",
            },
        )
        self.assertEqual(result.state, "DONE")
        self.assertEqual(result.repair_attempts, 1)
        self.assertEqual(worker.payloads[0]["existing_branch"], "sigma/issue-7")
        self.assertEqual(
            worker.payloads[0]["pull_request_url"],
            "https://github.com/owner/repo/pull/8",
        )

    def test_unverified_independent_review_blocks_merge(self):
        success = [{
            "id": 1,
            "name": "tests",
            "status": "completed",
            "conclusion": "success",
            "head_sha": "head123",
        }]
        github = FakeGitHub([success])
        delivery = DeliverySupervisor(
            github,
            FakeWorker(),
            FakeOrchestrator(["COMPLETE_WITH_UNVERIFIED_ITEMS"]),
            poll_seconds=0,
            ci_timeout_seconds=1,
        )
        result = delivery.finish(
            repository="owner/repo",
            issue_number=7,
            mission_id="mission-1",
            objective="Fix feature",
            issue_body="Acceptance criteria",
            worker_result={
                "status": "TESTED",
                "branch": "sigma/issue-7",
                "pull_request_url": "https://github.com/owner/repo/pull/8",
            },
        )
        self.assertEqual(result.state, "REVIEW_BLOCKED")
        self.assertEqual(github.merged, [])


    def test_generic_completion_is_not_approval(self):
        self.assertFalse(_review_passed({"id": "m", "status": "COMPLETE"}, "head123", "code"))
        self.assertFalse(_review_passed({"id": "m", "status": "COMPLETE", "final_output": "PASS"}, "head123", "code"))

    def test_exact_head_and_gate_required(self):
        valid = {"id": "m", "status": "COMPLETE", "final_output": json.dumps(
            {"verdict": "PASS", "head_sha": "head123", "gate": "security"})}
        self.assertTrue(_review_passed(valid, "head123", "security"))
        self.assertFalse(_review_passed(valid, "head456", "security"))
        self.assertFalse(_review_passed(valid, "head123", "code"))
        self.assertFalse(_review_passed(dict(valid, id=""), "head123", "security"))
        self.assertFalse(_review_passed(dict(valid, status="COMPLETE_WITH_UNVERIFIED_ITEMS"), "head123", "security"))

    def test_ambiguous_or_failed_verdict_rejected(self):
        for raw in (
            '{"verdict":"FAIL","head_sha":"head123","gate":"code"}',
            '{"verdict":"FAIL","verdict":"PASS","head_sha":"head123","gate":"code"}',
            '{"verdict":"PASS","head_sha":"head123","gate":"code","findings":"unresolved"}',
            'PASS but important evidence is missing',
        ):
            with self.subTest(raw=raw):
                self.assertFalse(_review_passed({"id": "m", "status": "COMPLETE", "final_output": raw}, "head123", "code"))

    def test_security_mission_completion_without_verdict_never_merges(self):
        class MissingSecurityVerdict(FakeOrchestrator):
            def run(self, prompt, **kwargs):
                result = super().run(prompt, **kwargs)
                if kwargs["requested_by"] == "sigma-security-gatekeeper":
                    result.pop("final_output")
                return result
        github = FakeGitHub([[{"id": 1, "head_sha": "head123", "status": "completed", "conclusion": "success"}]])
        delivery = DeliverySupervisor(github, FakeWorker(), MissingSecurityVerdict(), poll_seconds=0)
        result = delivery.finish(repository="owner/repo", issue_number=7,
            mission_id="mission-1", objective="Fix feature", issue_body="Acceptance criteria",
            worker_result={"branch": "sigma/issue-7", "pull_request_url": "https://github.com/owner/repo/pull/8"})
        self.assertEqual(result.state, "SECURITY_BLOCKED")
        self.assertEqual(github.merged, [])
        self.assertEqual(github.closed, [])

    def test_missing_patch_blocks_before_review(self):
        class MissingPatch(FakeGitHub):
            def pull_request_files(self, repository, number):
                return [{"filename": "sigma_runtime/example.py", "patch": None}]
        github = MissingPatch([[{"id": 1, "head_sha": "head123", "status": "completed", "conclusion": "success"}]])
        reviewer = FakeOrchestrator()
        delivery = DeliverySupervisor(github, FakeWorker(), reviewer, poll_seconds=0)
        result = delivery.finish(repository="owner/repo", issue_number=7,
            mission_id="mission-1", objective="Fix feature", issue_body="Acceptance criteria",
            worker_result={"branch": "sigma/issue-7", "pull_request_url": "https://github.com/owner/repo/pull/8"})
        self.assertEqual(result.state, "REVIEW_BLOCKED")
        self.assertEqual(reviewer.calls, [])
        self.assertEqual(github.merged, [])


if __name__ == "__main__":
    unittest.main()
