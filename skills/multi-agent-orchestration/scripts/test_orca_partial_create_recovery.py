#!/usr/bin/env python3
"""Isolated actual-Git consumer tests; no live Orca or original business assets."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("recovery", HERE / "orca-partial-create-recovery.py")
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(path, *args):
    result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr)
    return result.stdout.strip()


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="partial-recovery-test-")
        self.root = Path(self.temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.name", "Isolated Fixture")
        git(self.repo, "config", "user.email", "fixture@example.invalid")
        (self.repo / "README.md").write_text("fixture\n")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-qm", "fixture")
        self.wt = self.root / "partial-tree"
        git(self.repo, "worktree", "add", "-qb", "feat-attempt", str(self.wt))
        self.head = git(self.wt, "rev-parse", "HEAD")
        self.common = Path(git(self.wt, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        self.claims = self.root / "claims"
        self.claims.mkdir(mode=0o700)
        self.calls = self.root / "calls.jsonl"
        self.state_file = self.root / "state.json"
        self.i = dict(project=str(self.repo), common_dir=str(self.common), worktree=str(self.wt),
                      branch="feat-attempt", head=self.head, session="original-session", orca_repo_id="repo-f",
                      orca_worktree_id="repo-f::" + str(self.wt), runtime_id="runtime-f")
        self.state = {"status": {"runtime": {"reachable": True, "runtimeId": "runtime-f"}},
            "repo show": {"repo": {"id": "repo-f", "path": str(self.repo)}},
            "worktree show": {"worktree": {"id": self.i["orca_worktree_id"], "repoId": "repo-f",
                "path": str(self.wt), "branch": "feat-attempt", "isMainWorktree": False, "isArchived": False}},
            "terminal list": {"terminals": []}}
        self.save_state()
        self.orca = self.root / "orca-fake.py"
        self.orca.write_text("#!/usr/bin/env python3\nimport json,pathlib,sys\n"
            f"s=pathlib.Path({str(self.state_file)!r})\nl=pathlib.Path({str(self.calls)!r})\n"
            "with l.open('a') as f:f.write(json.dumps(sys.argv[1:])+'\\n')\n"
            "k=sys.argv[1] if sys.argv[1]=='status' else ' '.join(sys.argv[1:3])\n"
            "print(json.dumps({'ok':True,'result':json.loads(s.read_text())[k], '_meta':{'runtimeId':'runtime-f'}}))\n")
        self.orca.chmod(0o700)
        self.argv = ["bash", "spawn-worker.sh", "--project", str(self.repo), "--branch", "feat-attempt",
            "--session", "original-session", "--verification-contract", str(self.root / "verification.json"),
            "--require-verification", "--allow-paths", "README.md", "--command", "mcode exec --permission full"]
        artifacts = {"argv": json.dumps(self.argv).encode(), "failure": b"runtime_unavailable\n",
            "worktree": json.dumps({"ok": True, "result": self.state["worktree show"],
                                     "_meta": {"runtimeId": "runtime-f"}}).encode(),
            "value": b'{"task":"original"}', "prompt": b"private fixture prompt",
            "verification": b'{"task":"original","verify":"required"}'}
        self.c = {"schema": r.SCHEMA, "attempt_id": "attempt-f", "created_at": time.time(),
            "approved_by": "fixture-root", "authorization_source": "fixture-human-turn", "failure_exit_code": 64,
            "identity": self.i, "helper_sha256": sha((HERE / "borrowed-worktree.py").read_bytes()), "artifacts": {}}
        for name, raw in artifacts.items():
            p = self.root / (name + ".json")
            p.write_bytes(raw)
            p.chmod(0o600)
            self.c["artifacts"][name] = {"path": str(p), "sha256": sha(raw)}
        self.contract = self.root / "contract.json"
        self.save()
        self.real_helper = r.helper
        # This observer replacement exists only in test source. Production CLI
        # has no fake-census option and executes the exact frozen helper bytes.
        def isolated_helper(contract):
            module = self.real_helper(contract)
            module.no_writer = lambda *args, **kwargs: [os.getpid()]
            return module
        self.patch = patch.object(r, "helper", side_effect=isolated_helper)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def save(self):
        self.contract.write_text(json.dumps(self.c))
        self.contract.chmod(0o600)

    def save_state(self):
        self.state_file.write_text(json.dumps(self.state))

    def inspect(self):
        return r.inspect(str(self.contract), str(self.orca))

    def acquire(self, callback=lambda c, o: True):
        return r.acquire(str(self.contract), str(self.orca), str(self.claims), os.getpid(), admission_check=callback)

    def refused(self, action, code):
        with self.assertRaisesRegex(r.Refused, code):
            action()

    def unchanged(self):
        self.assertEqual(git(self.wt, "status", "--porcelain"), "")
        self.assertEqual(git(self.wt, "rev-parse", "HEAD"), self.head)
        self.assertFalse((self.wt / ".claude").exists())
        self.assertFalse((self.common / "agent-authority").exists())
        if self.calls.exists():
            for argv in map(json.loads, self.calls.read_text().splitlines()):
                self.assertIn(argv[:1] if argv[0] == "status" else argv[:2],
                    [["status"], ["repo", "show"], ["worktree", "show"], ["terminal", "list"]])

    def test_exact_intake_claim_validate_and_duplicate(self):
        self.assertFalse(self.inspect()["dispatch_ready"])
        observations = []
        def actual_gate(c, o):
            result = subprocess.run(["git", "-C", str(self.wt), "diff", "--quiet"], check=False)
            observations.append(o["contract_sha256"])
            return result.returncode == 0
        claim = self.acquire(actual_gate)
        self.assertEqual(len(observations), 1)
        self.assertTrue(claim["intake_only"])
        self.assertTrue(claim["requires_spawn_early_gates"])
        self.assertEqual(r.validate(str(self.contract), str(self.orca), claim["claim_path"], str(self.claims),
            os.getpid())["attempt_id"], "attempt-f")
        self.refused(self.acquire, "attempt_already_claimed")
        self.unchanged()

    def test_real_gate_denial_and_json_status_refused(self):
        def denied(c, o):
            result = subprocess.run([sys.executable, "-c", "raise SystemExit(64)"], check=False)
            return result.returncode == 0
        self.refused(lambda: self.acquire(denied), "fresh_admission_denied")
        self.refused(lambda: self.acquire({"ok": True}), "actual_admission_callback_required")
        self.assertEqual(list(self.claims.iterdir()), [])
        self.unchanged()

    def test_gate_drift_refused_before_claim(self):
        def changed(c, o):
            (self.wt / "unexpected").write_text("changed")
            return True
        self.refused(lambda: self.acquire(changed), "worktree_dirty")
        self.assertEqual(list(self.claims.iterdir()), [])

    def test_unknown_or_writer_census_refused(self):
        for code in ("process_cwd_unknown", "active_native_writer"):
            def failing(c):
                module = self.real_helper(c)
                def fail(*args, **kwargs):
                    raise module.Refused(code)
                module.no_writer = fail
                return module
            with patch.object(r, "helper", side_effect=failing):
                self.refused(self.acquire, code)
        self.assertEqual(list(self.claims.iterdir()), [])
        self.unchanged()

    def test_dirty_or_ignored_assets_refused(self):
        (self.wt / "README.md").write_text("dirty")
        self.refused(self.inspect, "worktree_dirty")
        (self.wt / "README.md").write_text("fixture\n")
        (self.common / "info" / "exclude").write_text("ignored\n")
        (self.wt / "ignored").write_text("unknown")
        self.refused(self.inspect, "ignored_assets_uncovered")

    def test_head_and_common_dir_drift(self):
        self.i["head"] = "0" * 40
        self.save()
        self.refused(self.inspect, "git_branch_or_head_drift")
        self.i["head"] = self.head
        self.i["common_dir"] = str(self.repo)
        self.save()
        self.refused(self.inspect, "git_common_dir_mismatch")

    def test_original_drift_duplicate_argv_and_stale_contract(self):
        p = Path(self.c["artifacts"]["argv"]["path"])
        p.write_text(json.dumps(self.argv + ["--project", str(self.repo)]))
        self.refused(self.inspect, "original_artifact_drift")
        self.c["artifacts"]["argv"]["sha256"] = sha(p.read_bytes())
        self.save()
        self.refused(self.inspect, "attempt_argv_binding_unknown")
        self.c["created_at"] = time.time() - 121
        self.save()
        self.refused(self.inspect, "contract_schema_or_stale")

    def test_context_and_authority_refused(self):
        context = self.wt / ".claude" / "agent-sessions" / "existing"
        context.mkdir(parents=True)
        self.refused(self.inspect, "existing_session")
        context.rmdir()
        context.parent.rmdir()
        context.parent.parent.rmdir()
        authority = self.common / "agent-authority"
        authority.mkdir()
        (authority / "original-session.json").write_text("{}")
        self.refused(self.inspect, "existing_authority")

    def test_runtime_repo_and_worktree_drift(self):
        self.state["status"]["runtime"]["runtimeId"] = "other"
        self.save_state()
        self.refused(self.inspect, "runtime_drift")
        self.state["status"]["runtime"]["runtimeId"] = "runtime-f"
        self.state["repo show"]["repo"]["path"] = str(self.wt)
        self.save_state()
        self.refused(self.inspect, "orca_repo_mismatch")
        self.state["repo show"]["repo"]["path"] = str(self.repo)
        self.state["worktree show"]["worktree"]["repoId"] = "other"
        self.save_state()
        self.refused(self.inspect, "orca_worktree_mismatch")

    def test_authority_race_during_census_refused(self):
        def racing(c):
            module = self.real_helper(c)
            def observe(*args, **kwargs):
                authority = self.common / "agent-authority"
                authority.mkdir(exist_ok=True)
                (authority / "original-session.json").write_text("{}")
                return [os.getpid()]
            module.no_writer = observe
            return module
        with patch.object(r, "helper", side_effect=racing):
            self.refused(self.acquire, "existing_authority")
        self.assertEqual(list(self.claims.iterdir()), [])

    def test_any_terminal_or_incomplete_inventory_refused(self):
        for state, code in [({"terminals": [], "hasMore": True}, "terminal_inventory_incomplete"),
                            ({"terminals": [{"connected": False}]}, "existing_or_unknown_terminal"),
                            ({}, "existing_or_unknown_terminal")]:
            self.state["terminal list"] = state
            self.save_state()
            self.refused(self.inspect, code)

    def test_claim_root_mode_symlink_or_original_resource_refused(self):
        self.claims.chmod(0o755)
        self.refused(self.acquire, "claim_root_untrusted")
        self.claims.chmod(0o700)
        link = self.root / "link"
        link.symlink_to(self.claims)
        self.refused(lambda: r.acquire(str(self.contract), str(self.orca), str(link), os.getpid(),
            admission_check=lambda c, o: True), "symlink_path")
        self.refused(lambda: r.acquire(str(self.contract), str(self.orca), str(self.common), os.getpid(),
            admission_check=lambda c, o: True), "claim_root_untrusted|claim_root_inside_original_resource")

    def test_resource_contention_and_incomplete_claim_retained(self):
        (self.claims / ("worktree-" + sha(str(self.wt).encode()))).mkdir(mode=0o700)
        self.refused(self.acquire, "worktree_already_claimed")
        self.refused(self.acquire, "attempt_already_claimed")
        self.unchanged()

    def test_actual_concurrent_claim_exactly_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        barrier = threading.Barrier(2)
        def gate(c, o):
            barrier.wait(timeout=10)
            return True
        def attempt():
            try:
                return self.acquire(gate)["claim_state"]
            except r.Refused as exc:
                return str(exc)
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(lambda _: attempt(), range(2)))
        self.assertCountEqual(outcomes, ["intake_reserved", "attempt_already_claimed"])
        self.unchanged()

    def test_claim_binding_drift(self):
        claim = self.acquire()
        p = Path(claim["claim_path"])
        record = json.loads(p.read_text())
        record["owner_pid"] += 1
        p.write_text(json.dumps(record))
        self.refused(lambda: r.validate(str(self.contract), str(self.orca), str(p), str(self.claims),
            os.getpid()), "claim_binding_mismatch")

    def test_frozen_census_source_drift(self):
        self.c["helper_sha256"] = "0" * 64
        self.save()
        self.refused(self.inspect, "census_helper_drift")

    def test_cli_has_no_ungated_acquire(self):
        result = subprocess.run([sys.executable, str(HERE / "orca-partial-create-recovery.py"), "acquire",
            "--contract", str(self.contract), "--orca-bin", str(self.orca)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(list(self.claims.iterdir()), [])
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
