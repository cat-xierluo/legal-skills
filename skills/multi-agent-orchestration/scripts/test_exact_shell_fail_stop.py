#!/usr/bin/env python3
"""Bounded regression for the Claude exact-only first-denial stop contract."""

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


GUARD = Path(__file__).with_name("dependency-install-guard.py")


class ExactShellFailStopTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mao-shell-denial-")
        self.addCleanup(self.temp.cleanup)
        authority_dir = Path(self.temp.name) / ".git" / "agent-authority"
        authority_dir.mkdir(parents=True)
        self.authority = authority_dir / "session.json"
        self.completion = authority_dir / "session.completion.json"
        self.denial = authority_dir / "session.shell-denial.json"
        self.authority.write_text(json.dumps({"schema": "multi-agent-orchestration.authority-receipt.v1"}))
        authority_sha = hashlib.sha256(self.authority.read_bytes()).hexdigest()
        self.completion.write_text(json.dumps({
            "schema": "multi-agent-orchestration.completion-authority.v1",
            "authority_receipt_file": str(self.authority),
            "authority_receipt_sha256": authority_sha,
            "runtime_id": "runtime-test", "run_id": "run-test", "task_id": "task-test",
            "dispatch_id": "dispatch-test", "terminal_handle": "term-test",
        }))
        auth = {
            "policy": "deny_by_default", "authorization_source": "",
            "authorized_commands": [], "allowed_shell_commands": ["pwd"],
            "allowed_write_paths": [], "shell_policy": "exact_only",
        }
        self.env = os.environ.copy()
        self.env.update({
            "WORKER_GUARD_BACKEND": "claude-code",
            "WORKER_INSTALL_AUTH_FILE": "",
            "WORKER_INSTALL_AUTH_B64": base64.b64encode(json.dumps(auth).encode()).decode(),
            "WORKER_AUTHORITY_RECEIPT_FILE": str(self.authority),
            "WORKER_AUTHORITY_RECEIPT_CONTENT_SHA256": authority_sha,
            "WORKER_COMPLETION_AUTHORITY_FILE": str(self.completion),
        })

    def guard(self, command, env=None):
        result = subprocess.run(
            [sys.executable, str(GUARD)],
            input=json.dumps({"tool_name": "Bash", "tool_use_id": "tool-test", "tool_input": {"command": command}}),
            text=True, capture_output=True, env=env or self.env, check=True,
        )
        return json.loads(result.stdout) if result.stdout else {}

    def test_first_denial_stops_and_binds_dispatch(self):
        self.assertEqual(self.guard("pwd"), {})
        self.assertFalse(self.denial.exists())
        result = self.guard("ls")
        self.assertIs(result["continue"], False)
        self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
        receipt = json.loads(self.denial.read_text())
        self.assertEqual(receipt["dispatch_id"], "dispatch-test")
        self.assertEqual(receipt["code"], "SHELL_COMMAND_NOT_ALLOWLISTED")
        self.assertEqual(receipt["command_sha256"], hashlib.sha256(b"ls").hexdigest())
        self.assertNotIn('"command":"ls"', self.denial.read_text())
        self.assertEqual(self.denial.stat().st_mode & 0o777, 0o600)
        original = self.denial.read_bytes()
        self.assertIs(self.guard("ls")["continue"], False)
        self.assertEqual(self.denial.read_bytes(), original)
        self.assertIs(self.guard("pwd")["continue"], False)

    def test_parallel_denials_publish_one_receipt(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.guard, ("ls", "grep pattern file")))
        self.assertTrue(all(item["continue"] is False for item in results))
        receipt = json.loads(self.denial.read_text())
        self.assertEqual(receipt["dispatch_id"], "dispatch-test")
        self.assertIn(receipt["command_sha256"], {
            hashlib.sha256(command.encode()).hexdigest() for command in ("ls", "grep pattern file")
        })

    def test_tampered_receipt_fails_closed(self):
        self.guard("ls")
        receipt = json.loads(self.denial.read_text())
        receipt["dispatch_id"] = "another-dispatch"
        self.denial.write_text(json.dumps(receipt))
        result = self.guard("pwd")
        self.assertIs(result["continue"], False)
        self.assertIn("不可验证", result["stopReason"])

    def test_completion_hash_drift_fails_closed(self):
        self.guard("ls")
        completion = json.loads(self.completion.read_text())
        completion["extra"] = "drift"
        self.completion.write_text(json.dumps(completion))
        result = self.guard("pwd")
        self.assertIs(result["continue"], False)
        self.assertIn("不可验证", result["stopReason"])

    def test_invalid_authorization_stops_before_any_tool(self):
        env = dict(self.env, WORKER_INSTALL_AUTH_B64="not-base64")
        result = self.guard("pwd", env)
        self.assertIs(result["continue"], False)
        self.assertFalse(self.denial.exists())

    def test_malformed_shell_input_stops_and_records(self):
        result = subprocess.run(
            [sys.executable, str(GUARD)],
            input=json.dumps({"tool_name": "Bash", "tool_use_id": "invalid-shell", "tool_input": {}}),
            text=True, capture_output=True, env=self.env, check=True,
        )
        output = json.loads(result.stdout)
        self.assertIs(output["continue"], False)
        self.assertEqual(json.loads(self.denial.read_text())["code"], "INSTALL_GUARD_INPUT_INVALID")

    def test_receipt_failure_still_stops(self):
        env = dict(self.env, WORKER_COMPLETION_AUTHORITY_FILE=str(self.authority))
        result = self.guard("ls", env)
        self.assertIs(result["continue"], False)
        self.assertFalse(self.denial.exists())
        self.assertIn("回执不可验证", result["stopReason"])

    def test_default_policy_keeps_existing_denial_behavior(self):
        auth = json.loads(base64.b64decode(self.env["WORKER_INSTALL_AUTH_B64"]))
        auth["shell_policy"] = "safe_lifecycle_plus_exact"
        env = dict(self.env, WORKER_INSTALL_AUTH_B64=base64.b64encode(json.dumps(auth).encode()).decode())
        result = self.guard("python3 -c 'pass'", env)
        self.assertNotIn("continue", result)
        self.assertFalse(self.denial.exists())


if __name__ == "__main__":
    unittest.main()
