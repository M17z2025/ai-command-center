"""Regression coverage of the Qwen text-edit bridge without remote inference."""
import json
import os
import stat
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.sigma_qwen_edit import EditRejected, propose_edit


class QwenEditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "scripts").mkdir()
        self.path = self.root / "scripts/example.py"
        self.old = "def answer():\n    return 1\n"
        self.path.write_text(self.old, encoding="utf-8")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "fixture")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True,
                              capture_output=True, text=True).stdout

    @staticmethod
    def replacement(text):
        return lambda prompt: json.dumps({"replacement": text})

    def test_preview_and_apply(self):
        new = self.old.replace("1", "2")
        diff = propose_edit(self.root, "scripts/example.py", self.old, "Return two",
                            generate=self.replacement(new))
        self.assertIn("+    return 2", diff)
        self.assertEqual(self.path.read_text(), self.old)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(propose_edit(self.root, "scripts/example.py", self.old, "Return two",
                                     generate=self.replacement(new), apply=True), diff)
        self.assertEqual(self.path.read_text(), new)
        self.assertEqual(self.git("diff", "--name-only").strip(), "scripts/example.py")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_reject_unapproved_path_and_stale_preimage(self):
        for path, old in (("../example.py", self.old),
                          (".github/workflows/ci.yml", self.old),
                          ("scripts/example.py", "missing")):
            with self.subTest(path=path, old=old):
                with self.assertRaises(EditRejected):
                    propose_edit(self.root, path, old, "Change",
                                 generate=self.replacement("pass"), apply=True)
        self.assertEqual(self.path.read_text(), self.old)

    def test_reject_dirty_file_before_generation(self):
        self.path.write_text(self.old + "# dirty\n")
        with self.assertRaisesRegex(EditRejected, "uncommitted"):
            propose_edit(self.root, "scripts/example.py", self.old, "Change",
                         generate=lambda _: self.fail("Model must not be called"), apply=True)

    def test_reject_bad_model_output_and_noop(self):
        for output in ("not json", '{"replacement":"pass","path":"other.py"}',
                       '{"replacement":"def invalid("}', json.dumps({"replacement": self.old}),
                       '{"replacement":""}'):
            with self.subTest(output=output):
                with self.assertRaises(EditRejected):
                    propose_edit(self.root, "scripts/example.py", self.old, "Change",
                                 generate=lambda _: output, apply=True)
        self.assertEqual(self.path.read_text(), self.old)

    def test_reject_symlink_and_ambiguous_preimage(self):
        link = self.root / "scripts/link.py"
        link.symlink_to(self.path)
        with self.assertRaises(EditRejected):
            propose_edit(self.root, "scripts/link.py", self.old, "Change",
                         generate=self.replacement("pass"), apply=True)
        self.path.write_text(self.old + self.old)
        self.git("add", "scripts/example.py")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "duplicate preimage")
        with self.assertRaisesRegex(EditRejected, "exactly once"):
            propose_edit(self.root, "scripts/example.py", self.old, "Change",
                         generate=self.replacement("pass"), apply=True)

    def test_reject_hardlinked_file_before_generation(self):
        outside = self.root / "outside.py"
        os.link(self.path, outside)
        with self.assertRaisesRegex(EditRejected, "unshared"):
            propose_edit(self.root, "scripts/example.py", self.old, "Change",
                         generate=lambda _: self.fail("Model must not be called"), apply=True)
        self.assertEqual(outside.read_text(), self.old)

    def test_atomic_apply_preserves_mode_and_replaces_inode(self):
        self.path.chmod(0o644)
        before = self.path.stat()
        propose_edit(self.root, "scripts/example.py", self.old, "Return two",
                     generate=self.replacement(self.old.replace("1", "2")), apply=True)
        after = self.path.stat()
        self.assertNotEqual(before.st_ino, after.st_ino)
        self.assertEqual(stat.S_IMODE(after.st_mode), stat.S_IMODE(before.st_mode))
        self.assertEqual(list(self.path.parent.glob(".sigma-edit-*")), [])

    def test_reject_concurrent_change(self):
        def changed(_):
            self.path.write_text(self.old + "# concurrent change\n")
            return json.dumps({"replacement": "def answer():\n    return 2\n"})
        with self.assertRaises(EditRejected):
            propose_edit(self.root, "scripts/example.py", self.old, "Change",
                         generate=changed, apply=True)
        self.assertTrue(self.path.read_text().endswith("# concurrent change\n"))


if __name__ == "__main__":
    unittest.main()
