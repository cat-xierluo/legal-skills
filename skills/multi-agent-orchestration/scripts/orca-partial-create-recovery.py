#!/usr/bin/env python3
"""Read-only intake for one explicitly authorized failed Orca create attempt.

No CLI acquisition or launch exists. The internal acquire API requires an
actual admission callback and only claims intake; ordinary spawn gates,
Session/authority creation and worker launch remain the integration owner's job.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import types

SCHEMA = "multi-agent-orchestration.partial-create-recovery.v1"
CLAIM_SCHEMA = "multi-agent-orchestration.partial-create-claim.v1"
HERE = Path(__file__).resolve().parent
ARTIFACTS = ("argv", "failure", "worktree", "value", "prompt", "verification")


class Refused(ValueError):
    pass


def need(condition, code):
    if not condition:
        raise Refused(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value, exists=True):
    need(isinstance(value, str) and value.startswith("/") and ".." not in Path(value).parts
         and not any(ord(c) < 32 for c in value), "path_invalid")
    p = Path(value)
    if p.parts[1:2] in (("tmp",), ("var",)):
        p = Path("/private") / p.relative_to("/")
    cursor = Path("/")
    for part in p.parts[1:]:
        cursor /= part
        need(not cursor.is_symlink(), "symlink_path")
    return p.resolve(strict=exists)


def read(path):
    p = canonical(str(path))
    s = p.stat()
    need(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid()
         and not s.st_mode & 0o022 and s.st_size <= 1024 * 1024, "input_untrusted")
    return p.read_bytes()


def load(path):
    raw = read(path)
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError):
        raise Refused("input_json_unknown")
    need(isinstance(value, dict), "input_schema_unknown")
    return value, sha(raw)


def run(argv):
    try:
        result = subprocess.run(argv, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        raise Refused("dependency_or_read_unavailable")
    need(result.returncode == 0, "dependency_or_read_failed")
    return result.stdout


def git(path, *args):
    return run(["git", "-C", str(path), *args])


def helper(contract):
    # Freeze the exact bytes that will execute. Do not import a mutable path
    # after checking its hash; the complete UID/cwd census remains unchanged.
    path = HERE / "borrowed-worktree.py"
    raw = read(path)
    need(sha(raw) == contract.get("helper_sha256"), "census_helper_drift")
    module = types.ModuleType("partial_create_census")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def rpc(binary, *args, expected_runtime=None):
    binary = canonical(binary)
    need(binary.is_file() and os.access(binary, os.X_OK), "orca_binary_unavailable")
    try:
        receipt = json.loads(run([str(binary), *args, "--json"]))
    except (ValueError, UnicodeError):
        raise Refused("orca_response_unknown")
    need(isinstance(receipt, dict) and receipt.get("ok") is True
         and isinstance(receipt.get("result"), dict), "orca_response_unknown")
    if expected_runtime is not None:
        need(receipt.get("_meta", {}).get("runtimeId") == expected_runtime, "orca_receipt_runtime_drift")
    return receipt


def flag(argv, name):
    values = [argv[i + 1] for i, item in enumerate(argv[:-1]) if item == name]
    need(len(values) == 1 and isinstance(values[0], str) and bool(values[0]), "attempt_argv_binding_unknown")
    return values[0]


def contract_inputs(path):
    c, digest = load(path)
    need(c.get("schema") == SCHEMA and isinstance(c.get("created_at"), (int, float))
         and not isinstance(c["created_at"], bool) and 0 <= time.time() - c["created_at"] <= 120,
         "contract_schema_or_stale")
    for key in ("attempt_id", "approved_by", "authorization_source"):
        need(isinstance(c.get(key), str) and bool(c[key].strip()), "explicit_recovery_authorization_required")
    need(c.get("failure_exit_code") == 64 and isinstance(c.get("identity"), dict)
         and isinstance(c.get("artifacts"), dict), "failed_attempt_binding_unknown")
    identity = c["identity"]
    for key in ("project", "common_dir", "worktree", "branch", "head", "session", "orca_repo_id", "orca_worktree_id", "runtime_id"):
        need(isinstance(identity.get(key), str) and bool(identity[key]), "identity_incomplete")
    need(re.fullmatch(r"[0-9a-f]{40}", identity["head"]) is not None
         and re.fullmatch(r"[A-Za-z0-9_.-]+", identity["session"]) is not None, "identity_invalid")
    originals = {}
    for name in ARTIFACTS:
        item = c["artifacts"].get(name)
        need(isinstance(item, dict) and re.fullmatch(r"[0-9a-f]{64}", item.get("sha256", "")) is not None,
             "artifact_binding_unknown")
        raw = read(item["path"])
        need(sha(raw) == item["sha256"], "original_artifact_drift")
        originals[name] = raw
    try:
        argv = json.loads(originals["argv"])
        original = json.loads(originals["worktree"])
    except (ValueError, UnicodeError):
        raise Refused("original_attempt_unknown")
    need(isinstance(argv, list) and all(isinstance(x, str) for x in argv), "attempt_argv_binding_unknown")
    need(canonical(flag(argv, "--project")) == canonical(identity["project"])
         and re.sub(r"[^A-Za-z0-9._-]", "", re.sub(r"[/\s]", "-", flag(argv, "--branch"))) == identity["branch"]
         and flag(argv, "--session") == identity["session"]
         and canonical(flag(argv, "--verification-contract")) == canonical(c["artifacts"]["verification"]["path"]),
         "attempt_argv_identity_mismatch")
    need("--require-verification" in argv and "--allow-paths" in argv,
         "attempt_scope_or_verification_missing")
    need(isinstance(original, dict) and original.get("ok") is True, "original_worktree_unknown")
    worktree = original.get("result", {}).get("worktree", {})
    need(worktree.get("id") == identity["orca_worktree_id"]
         and worktree.get("repoId") == identity["orca_repo_id"]
         and canonical(worktree.get("path", "")) == canonical(identity["worktree"])
         and worktree.get("branch") == identity["branch"]
         and original.get("_meta", {}).get("runtimeId") == identity["runtime_id"], "original_worktree_identity_mismatch")
    return c, digest


def inspect(path, orca_bin, owner_pid=0):
    c, digest = contract_inputs(path)
    i = c["identity"]
    project, wt, common = (canonical(i[k]) for k in ("project", "worktree", "common_dir"))
    need(wt != project and not wt.is_relative_to(common), "resource_path_invalid")
    for p in (project, wt):
        actual = canonical(git(p, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
        need(actual == common, "git_common_dir_mismatch")
    rows = git(project, "worktree", "list", "--porcelain").decode().split("\n\n")
    matches = [r for r in rows if "worktree " + str(wt) in r.splitlines()]
    need(len(matches) == 1 and "branch refs/heads/" + i["branch"] in matches[0].splitlines(),
         "git_registration_mismatch")
    need(git(wt, "branch", "--show-current").decode().strip() == i["branch"]
         and git(wt, "rev-parse", "HEAD").decode().strip() == i["head"], "git_branch_or_head_drift")
    need(not git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all"), "worktree_dirty")
    census = helper(c)
    try:
        dirty_digest = census.dirty(str(wt))
        sessions = wt / ".claude" / "agent-sessions"
        canonical(str(sessions), exists=False)
        need(not sessions.exists() or sessions.is_dir() and not any(sessions.iterdir()), "existing_session")
        for suffix in (".json", ".completion.json", ".hook-attested.json"):
            authority = common / "agent-authority" / (i["session"] + suffix)
            canonical(str(authority), exists=False)
            need(not authority.exists(), "existing_authority")
        status = rpc(orca_bin, "status")["result"].get("runtime", {})
        need(status.get("reachable") is True and status.get("runtimeId") == i["runtime_id"], "runtime_drift")
        repo = rpc(orca_bin, "repo", "show", "--repo", "id:" + i["orca_repo_id"], expected_runtime=i["runtime_id"])["result"].get("repo", {})
        need(repo.get("id") == i["orca_repo_id"] and canonical(repo.get("path", "")) == project, "orca_repo_mismatch")
        w = rpc(orca_bin, "worktree", "show", "--worktree", "id:" + i["orca_worktree_id"], expected_runtime=i["runtime_id"])["result"].get("worktree", {})
        need(w.get("id") == i["orca_worktree_id"] and w.get("repoId") == i["orca_repo_id"]
             and canonical(w.get("path", "")) == wt and w.get("branch") == i["branch"]
             and w.get("isMainWorktree") is False and not w.get("isArchived"), "orca_worktree_mismatch")
        receipt = rpc(orca_bin, "terminal", "list", "--worktree", "id:" + i["orca_worktree_id"], expected_runtime=i["runtime_id"])
        terminals = receipt["result"]
        need(not terminals.get("truncated") and not terminals.get("hasMore") and not terminals.get("nextCursor")
             and not terminals.get("pagination", {}).get("nextCursor"), "terminal_inventory_incomplete")
        need(terminals.get("terminals") == [], "existing_or_unknown_terminal")
        census.no_writer(str(wt), controller_pid=owner_pid)
    except census.Refused as exc:
        raise Refused(str(exc))
    # Repeat file identity/clean checks after slow runtime/process observations.
    need(git(wt, "rev-parse", "HEAD").decode().strip() == i["head"]
         and git(wt, "branch", "--show-current").decode().strip() == i["branch"]
         and not git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all")
         and census.dirty(str(wt)) == dirty_digest, "resource_observation_drift")
    # Authority lives outside Git status; repeat the absence check after census.
    need(not sessions.exists() or sessions.is_dir() and not any(sessions.iterdir()), "existing_session")
    for suffix in (".json", ".completion.json", ".hook-attested.json"):
        authority = common / "agent-authority" / (i["session"] + suffix)
        canonical(str(authority), exists=False)
        need(not authority.exists(), "existing_authority")
    status = rpc(orca_bin, "status")["result"].get("runtime", {})
    need(status.get("reachable") is True and status.get("runtimeId") == i["runtime_id"], "runtime_drift")
    need(contract_inputs(path)[1] == digest, "contract_drift")
    return {"ok": True, "schema": SCHEMA, "attempt_id": c["attempt_id"], "contract_sha256": digest,
            "identity": i, "dirty_sha256": dirty_digest, "intake_only": True,
            "dispatch_ready": False, "requires_spawn_early_gates": True}


def private_root(value, identity):
    root = canonical(value)
    s = root.stat()
    need(root.is_dir() and s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) == 0o700,
         "claim_root_untrusted")
    need(all(not root.is_relative_to(canonical(identity[k])) for k in ("project", "worktree", "common_dir")),
         "claim_root_inside_original_resource")
    return root


def write_exclusive(path, value):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def acquire(path, orca_bin, claim_root, owner_pid, *, admission_check):
    """Internal integration API. Never substitute a supplied JSON ok value.

    admission_check must execute the integration's real fresh early gates.
    Successful intake never authorizes skipping those gates at launch. A claim
    is permanent: failure after reservation retains it for explicit diagnosis.
    """
    need(callable(admission_check) and isinstance(owner_pid, int) and owner_pid > 0,
         "actual_admission_callback_required")
    before = inspect(path, orca_bin, owner_pid)
    c, digest = contract_inputs(path)
    root = private_root(claim_root, c["identity"])
    need(admission_check(c, before) is True, "fresh_admission_denied")
    after = inspect(path, orca_bin, owner_pid)
    need(before == after, "admission_resource_drift")
    attempt_key = sha(c["attempt_id"].encode())
    worktree_key = sha(c["identity"]["worktree"].encode())
    attempt, resource = root / ("attempt-" + attempt_key), root / ("worktree-" + worktree_key)
    try:
        attempt.mkdir(mode=0o700)
    except FileExistsError:
        raise Refused("attempt_already_claimed")
    try:
        resource.mkdir(mode=0o700)
    except FileExistsError:
        # Retain attempt reservation: ambiguous/concurrent intake is never retried automatically.
        raise Refused("worktree_already_claimed")
    record = dict(after, schema=CLAIM_SCHEMA, owner_pid=owner_pid,
                  owner_started=run(["ps", "-p", str(owner_pid), "-o", "lstart="]).decode().strip(),
                  claim_state="intake_reserved", created_at=time.time())
    need(bool(record["owner_started"]), "claim_owner_unknown")
    write_exclusive(attempt / "claim.json", record)
    write_exclusive(resource / "claim.json", record)
    final = inspect(path, orca_bin, owner_pid)
    need(final == after and contract_inputs(path)[1] == digest, "claim_recheck_failed")
    return dict(record, claim_path=str(attempt / "claim.json"))


def validate(path, orca_bin, claim_path, claim_root, owner_pid):
    observed = inspect(path, orca_bin, owner_pid)
    root = private_root(claim_root, observed["identity"])
    expected = root / ("attempt-" + sha(observed["attempt_id"].encode())) / "claim.json"
    need(canonical(claim_path) == expected, "claim_path_mismatch")
    for entry in (expected, root / ("worktree-" + sha(observed["identity"]["worktree"].encode())) / "claim.json"):
        canonical(str(entry))
        need(entry.parent.stat().st_uid == os.getuid() and stat.S_IMODE(entry.parent.stat().st_mode) == 0o700
             and entry.stat().st_uid == os.getuid() and stat.S_IMODE(entry.stat().st_mode) == 0o600,
             "claim_ledger_untrusted")
    record, _ = load(claim_path)
    need(record.get("schema") == CLAIM_SCHEMA and record.get("claim_state") == "intake_reserved"
         and record.get("owner_pid") == owner_pid and record.get("contract_sha256") == observed["contract_sha256"]
         and record.get("identity") == observed["identity"] and record.get("dirty_sha256") == observed["dirty_sha256"],
         "claim_binding_mismatch")
    need(record.get("owner_started") == run(["ps", "-p", str(owner_pid), "-o", "lstart="]).decode().strip(),
         "claim_owner_gone")
    counterpart = root / ("worktree-" + sha(observed["identity"]["worktree"].encode())) / "claim.json"
    need(load(counterpart)[0] == record, "claim_ledger_incomplete")
    return observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "validate"))
    parser.add_argument("--contract", required=True)
    parser.add_argument("--orca-bin", required=True)
    parser.add_argument("--owner-pid", type=int, default=0)
    parser.add_argument("--claim-path")
    parser.add_argument("--claim-root")
    args = parser.parse_args()
    try:
        if args.action == "inspect":
            result = inspect(args.contract, args.orca_bin, args.owner_pid)
        else:
            need(bool(args.claim_path) and bool(args.claim_root) and args.owner_pid > 0, "claim_validation_args_required")
            result = validate(args.contract, args.orca_bin, args.claim_path, args.claim_root, args.owner_pid)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (Refused, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        code = str(exc) if isinstance(exc, Refused) else "recovery_input_unknown"
        print(json.dumps({"ok": False, "error": code, "resources_retained": True}), file=sys.stderr)
        return 64


if __name__ == "__main__":
    raise SystemExit(main())
