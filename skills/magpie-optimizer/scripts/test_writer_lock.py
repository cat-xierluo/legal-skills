"""Only synthetic files, mocked CLI calls and local lock holders. Run with python3 -IBS."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import magpie_route as route
import magpie_change as change


class WriterChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "synthetic.json"
        self.lock = self.root / ".magpie-optimizer-writer.lock"
        self.existing = {"id": "existing", "members": ["demo/one"], "routing": "smart", "rules": []}
        route.save_new(self.path, {"providers": [{"id": "demo", "models": ["one"]}],
                                   "groups": [self.existing]})
        self.policy = {"schema": "magpie-route-policy.v1", "groups": [
            dict(self.existing, id="mpr-demo", stays="auto")]}
        self.spec = {"schema": "magpie-group-change.v1", "group": "existing",
                     "set": {"routing": "order"}, "append_rules": []}
        self.commands = []
        for name, value in (("config_path", lambda: self.path), ("cli", self.fake_cli)):
            mocked = patch.object(route, name, value)
            mocked.start()
            self.addCleanup(mocked.stop)

    def fake_cli(self, command):
        if command == ["--version"]:
            return "offline"
        self.commands.append(command)
        state = route.load(self.path)
        if command[:2] == ["group", "add"]:
            state["groups"].append(self.policy["groups"][0])
        elif command[:3] == ["group", "set", "existing"]:
            state["groups"][0]["routing"] = command[3].split("=")[1]
        else:
            raise route.Refused("synthetic_partial_failure")
        self.path.write_text(json.dumps(state))

    def run_plan(self, module, plan, name, previous=None):
        source = self.root / "plan.json"
        source.write_text(json.dumps(plan))
        receipt = self.root / name
        argv = ["offline", "apply", "--execute", "--plan", str(source),
                "--plan-sha256", route.sha(source), "--receipt", str(receipt)]
        if previous:
            argv.extend(["--reviewed-receipt", str(previous)])
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()):
            module.main()
        return route.load(receipt)

    def child(self, code):
        # No CLI discovery or real config path, including in the child.
        setup = """import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import magpie_route as m
path = Path(sys.argv[2])
m.config_path = lambda: path
m.cli = lambda args: sys.exit(91)
"""
        return subprocess.run([sys.executable, "-IBS", "-c", setup + code, str(SCRIPTS), str(self.path)],
                              timeout=10, capture_output=True, text=True)

    def test_both_entry_points_refuse_active_writer_before_receipt(self):
        def check_busy(command):
            if command != ["--version"]:
                child = self.child("""try:
    with m.writer_lock(path):
        sys.exit(1)
except m.Refused as exc:
    sys.exit(0 if str(exc) == "writer_busy" else 2)
""")
                self.assertEqual(child.returncode, 0, child.stderr)
            return self.fake_cli(command)

        with patch.object(route, "cli", check_busy):
            for module, spec in ((route, self.policy), (change, self.spec)):
                plan = module.make_plan(spec, self.path)
                with route.writer_lock(self.path), self.assertRaisesRegex(route.Refused, "writer_busy"):
                    self.run_plan(module, plan, "blocked")
                self.assertFalse((self.root / "blocked").exists())
                receipt = self.run_plan(module, plan, module.__name__)
                self.assertEqual(receipt["status"], "CONFIG_READBACK_VERIFIED")
        self.assertEqual(len(self.commands), 2)

    def test_exit_before_receipt_leaves_no_busy_lock_or_split_inode(self):
        child = self.child("""with m.writer_lock(path):
    os._exit(73)
""")
        self.assertEqual(child.returncode, 73, child.stderr)
        inode = self.lock.stat().st_ino
        plan = route.make_plan(self.policy, self.path)
        self.run_plan(route, plan, "done")
        self.assertEqual(self.lock.stat().st_ino, inode)
        with self.assertRaisesRegex(route.Refused, "receipt_exists"):
            self.run_plan(route, plan, "done")
        self.assertEqual(len(self.commands), 1)

    def test_crash_during_apply_requires_review_and_a_different_plan(self):
        plan = route.make_plan(self.policy, self.path)
        source = self.root / "interrupted.json"
        route.save_new(source, plan)
        prior = self.root / "running"
        child = self.child("""source = path.parent / "interrupted.json"
sys.argv = ["offline", "apply", "--plan", str(source), "--plan-sha256", m.sha(source),
            "--execute", "--receipt", str(path.parent / "running")]
m.cli = lambda args: "offline" if args == ["--version"] else os._exit(74)
m.main()
""")
        self.assertEqual(child.returncode, 74, child.stderr)
        original = route.load(prior)
        self.assertEqual(original["status"], "RUNNING_INSPECT_BEFORE_RETRY")
        with self.assertRaisesRegex(route.Refused, "receipt_exists"):
            self.run_plan(route, plan, "running")
        # run_plan rewrites the same JSON compactly, changing the file hash.
        with self.assertRaisesRegex(route.Refused, "must_not_replay"):
            self.run_plan(route, plan, "other", prior)
        fresh = change.make_plan(self.spec, self.path)
        with self.assertRaisesRegex(route.Refused, "inspect_previous"):
            self.run_plan(change, fresh, "other")
        wrong = self.root / "wrong"
        route.save_new(wrong, dict(original, plan_sha256="0" * 64))
        with self.assertRaisesRegex(route.Refused, "previous_receipt_mismatch"):
            self.run_plan(change, fresh, "other", wrong)
        with self.assertRaisesRegex(route.Refused, "configuration_drift"):
            self.run_plan(change, dict(fresh, config_sha256="0" * 64), "other", prior)
        self.assertFalse((self.root / "other").exists())
        self.assertEqual(self.commands, [])
        self.run_plan(change, fresh, "reviewed", prior)
        self.assertEqual(route.load(prior), original)
        self.assertEqual(len(self.commands), 1)

    def test_partial_failure_stops_then_allows_verified_recovery(self):
        spec = dict(self.spec, append_rules=[{"use": "demo/one", "effort": "high"}])
        plan = change.make_plan(spec, self.path)
        with self.assertRaisesRegex(route.Refused, "synthetic_partial_failure"):
            self.run_plan(change, plan, "stopped")
        receipt = route.load(self.root / "stopped")
        self.assertEqual(receipt["status"], "STOPPED_INSPECT_PARTIAL_STATE")
        self.assertFalse(receipt["auto_retry"])
        with self.assertRaisesRegex(route.Refused, "configuration_drift"):
            self.run_plan(change, plan, "replay")
        self.assertEqual(len(self.commands), 2)
        recovery = change.recovery_plan(plan, self.path)
        self.assertEqual(recovery["completed_source_steps"], 1)
        self.assertEqual(self.run_plan(change, recovery, "restore")["mode"], "restore")
        self.assertEqual(route.load(self.path)["groups"], [self.existing])

    def test_foreign_lock_target_is_not_followed(self):
        before = self.path.read_bytes()
        self.lock.symlink_to(self.path)
        with self.assertRaises(OSError):
            self.run_plan(route, route.make_plan(self.policy, self.path), "blocked")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.commands, [])


if __name__ == "__main__":
    unittest.main()
