"""Regression: narrative failure vocabulary must not defeat code-ready queue labels."""
from unittest import TestCase
from unittest.mock import patch

from sigma_runtime.portfolio_runner import _work_item


class ExplicitBlockerTests(TestCase):
    def issue(self, body, labels=("sigma:ready-for-code",), title="[P0] Repair coding worker"):
        return {
            "number": 158,
            "title": title,
            "body": body,
            "labels": [{"name": label} for label in labels],
        }

    def test_code_ready_issue_may_require_structured_blocked_result(self):
        with patch.dict("os.environ", {"SIGMA_RUNNER_REQUIRE_READY_LABEL": "1"}):
            item = _work_item(
                "M17z2025/ai-command-center",
                self.issue(
                    "Require a structured BLOCKED result when no diff exists. "
                    "Compare prior blocked runs and add a failing regression test."
                ),
            )
        self.assertTrue(item.executable)
        self.assertEqual(item.state, "EXECUTABLE")

    def test_owner_blocker_label_still_wins_over_ready_label(self):
        item = _work_item(
            "owner/repo",
            self.issue("Implement safe verification", labels=("sigma:ready-for-code", "blocked-owner")),
        )
        self.assertFalse(item.executable)
        self.assertEqual(item.state, "BLOCKED_OWNER")

    def test_explicit_status_blocks_even_with_ready_label(self):
        item = _work_item("owner/repo", self.issue("Status: BLOCKED — awaiting credentials"))
        self.assertFalse(item.executable)
        self.assertEqual(item.state, "BLOCKED_EXTERNAL")

    def test_explicit_blocker_blocks_even_with_ready_label(self):
        item = _work_item("owner/repo", self.issue("Blocker: external approval required"))
        self.assertFalse(item.executable)
        self.assertEqual(item.state, "BLOCKED_EXTERNAL")

    def test_none_blocker_is_not_a_blocker(self):
        item = _work_item("owner/repo", self.issue("Blockers: none\nAdd test for BLOCKED result"))
        self.assertTrue(item.executable)

    def test_blocked_title_marker_blocks(self):
        item = _work_item(
            "owner/repo", self.issue("Implement", title="[P0][BLOCKED] Needs approval")
        )
        self.assertFalse(item.executable)
        self.assertEqual(item.state, "BLOCKED_EXTERNAL")

    def test_non_ready_issue_stays_non_ready(self):
        with patch.dict("os.environ", {"SIGMA_RUNNER_REQUIRE_READY_LABEL": "1"}):
            item = _work_item("owner/repo", self.issue("Implement", labels=()))
        self.assertFalse(item.executable)
        self.assertEqual(item.state, "NOT_CODE_READY")

    def test_markdown_formatted_blockers_are_not_bypassed(self):
        for body in (
            "**Status:** BLOCKED — awaiting credentials",
            "__State:__ owner-gated",
            "- [ ] **Blocker:** external approval required",
            "### **Status:** external-gated",
            "> **Owner action required**",
            "Awaiting owner approval.",
            "External approval — pending",
        ):
            with self.subTest(body=body):
                item = _work_item("owner/repo", self.issue(body))
                self.assertFalse(item.executable)
                self.assertEqual(item.state, "BLOCKED_EXTERNAL")

    def test_formatted_resolved_blocker_is_not_a_gate(self):
        for body in ("**Blockers:** none", "__Blocker:__ resolved.", "Blocker — n/a"):
            with self.subTest(body=body):
                self.assertTrue(_work_item("owner/repo", self.issue(body)).executable)

    def test_external_and_colon_title_tags_block(self):
        for marker in ("[external-gated]", "[blocked:owner]", "[blocked:external]"):
            with self.subTest(marker=marker):
                item = _work_item("owner/repo", self.issue("Implement", title=marker + " Needs approval"))
                self.assertFalse(item.executable)

    def test_approval_words_cannot_substitute_for_ready_label(self):
        # Adversarial review claimed title/body markers could bypass the label.
        with patch.dict("os.environ", {"SIGMA_RUNNER_REQUIRE_READY_LABEL": "1"}):
            for marker in ("[approved]", "[ready]", "[sig-approved]"):
                with self.subTest(marker=marker):
                    for title, body in ((marker + " Implement", "Edit code"),
                                        ("Implement", marker + " Edit code")):
                        item = _work_item("owner/repo", self.issue(body, labels=(), title=title))
                        self.assertFalse(item.executable)
                        self.assertEqual(item.state, "NOT_CODE_READY")

    def test_blocked_labels_override_ready_label_without_blocking_text(self):
        with patch.dict("os.environ", {"SIGMA_RUNNER_REQUIRE_READY_LABEL": "1"}):
            for label, expected in (
                ("blocked-owner", "BLOCKED_OWNER"),
                ("blocked:owner", "BLOCKED_OWNER"),
                ("blocked-external", "BLOCKED_EXTERNAL"),
                ("blocked:external", "BLOCKED_EXTERNAL"),
            ):
                with self.subTest(label=label):
                    for labels in ((label,), (label, "sigma:ready-for-code")):
                        item = _work_item("owner/repo", self.issue("Implement feature", labels=labels))
                        self.assertFalse(item.executable)
                        self.assertEqual(item.state, expected)

    def test_unpunctuated_approval_gates_override_ready_label(self):
        for body in ("Status: Awaiting owner approval",
                     "State: awaiting legal approval",
                     "Blocked by external approval",
                     "Blocked by credentials"):
            with self.subTest(body=body):
                item = _work_item("owner/repo", self.issue(body))
                self.assertFalse(item.executable)
                self.assertEqual(item.state, "BLOCKED_EXTERNAL")
