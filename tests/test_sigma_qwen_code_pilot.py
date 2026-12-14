"""Offline launcher regression tests: Docker is stubbed, not real inference."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sigma_qwen_code_pilot.sh"


class QwenPilotTests(unittest.TestCase):
    def invoke(self, mode, reply="SIGMA_QWEN_OK", code=0, data="", model=None):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "docker"
            log = Path(tmp) / "args"
            stub.write_text(
                '#!/bin/sh\n'
                'printf "%s\\n" "$@" > "$MOCK_ARGS"\n'
                'printf "%s\\n" "$MOCK_REPLY"\n'
                'exit "$MOCK_EXIT"\n'
            )
            stub.chmod(0o700)
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                       MOCK_ARGS=str(log), MOCK_REPLY=reply, MOCK_EXIT=str(code))
            result = subprocess.run(
                ["bash", str(SCRIPT), mode] + ([model] if model else []), input=data, text=True,
                capture_output=True, env=env, timeout=10,
            )
            return result, log.read_text().splitlines() if log.exists() else []

    def test_smoke_exact_marker(self):
        result, args = self.invoke("smoke")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "SIGMA_QWEN_OK")
        for arg in ("--read-only", "--cap-drop", "ALL", "--max-tool-calls",
                    "0", "--system-prompt", "300", "--approval-mode", "default", "--exclude-tools"):
            self.assertIn(arg, args)
        self.assertNotIn("--privileged", args)
        self.assertNotIn("--volume", args)
        self.assertEqual(args[args.index("--model") + 1], "qwen3-coder:30b")
        excluded = args[args.index("--exclude-tools") + 1:args.index("--system-prompt")]
        for tool in ("agent", "shell", "write_file", "read_file", "execute", "web_fetch", "tool_call"):
            self.assertIn(tool, excluded)
        self.assertEqual(args[args.index("--max-tool-calls") + 1], "0")

    def test_model_allowlist(self):
        result, args = self.invoke("smoke", model="unapproved-model")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(args, [])
        result, args = self.invoke("smoke", model="sigma-worker-qwen3-16k:latest")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(args[args.index("--model") + 1], "sigma-worker-qwen3-16k:latest")

    def test_smoke_wrong_response_fails(self):
        result, _ = self.invoke("smoke", reply="not verified")
        self.assertNotEqual(result.returncode, 0)

    def test_inference_failure_propagates(self):
        result, _ = self.invoke("smoke", code=55)
        self.assertEqual(result.returncode, 55)

    def test_review_requires_nonempty_response(self):
        result, _ = self.invoke("review", reply="  ", data="Review this code")
        self.assertNotEqual(result.returncode, 0)

    def test_review_requires_input(self):
        result, args = self.invoke("review", data="")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(args, [])

    def test_version_disables_network(self):
        result, args = self.invoke("version", reply="0.30.0")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(args[args.index("--network") + 1], "none")


if __name__ == "__main__":
    unittest.main()
