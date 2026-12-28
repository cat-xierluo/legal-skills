"""Offline: python3 test-bash-version.py /path/to/bash3 /path/to/bash5"""
import subprocess
import sys
import tempfile
from pathlib import Path


def check(bash, old, root):
    scripts = Path(__file__).resolve().parent
    env = {"HOME": str(root), "PATH": str(root), "TMPDIR": str(root)}

    def run(*args):
        return subprocess.run([bash, "--noprofile", "--norc", *args], cwd=root,
                              env=env, capture_output=True, text=True, timeout=5)

    major = int(run("-c", 'echo "$BASH_VERSINFO"').stdout)
    assert (major < 4) == old, (bash, major)
    protocol = "orca-supervised-protocol.sh"
    result = run("-c", 'source "$1" && declare -F orca_supervised_task_spec >/dev/null'
                 ' && declare -F orchestration_closed_recovery_adopt >/dev/null', "_", protocol)
    # Satisfy the dependency lookup without exposing or running real tools.
    for name in "bash git jq python3 awk sed find date mktemp stat tmux".split():
        stub = root / name
        stub.write_text("#!/bin/sh\nexit 99\n")
        stub.chmod(0o700)
    deps = run(str(scripts / "check-dependencies.sh"))
    assert not deps.stderr, deps
    if not old:
        assert deps.returncode == 0 and "DEPENDENCY_OK: bash>=4" in deps.stdout, deps
        print("PASS: Bash 4+ dependency check")
        assert result.returncode == 0 and not result.stdout and not result.stderr, result
        print("PASS: Bash 4+ loads the protocol silently")
        return
    assert result.returncode == 64 and "bash 4+" in result.stderr and "syntax error" not in result.stderr, result
    print("PASS: old Bash rejects source before parsing functions")

    assert deps.returncode == 1 and deps.stdout.count("DEPENDENCY_MISSING:") == 1, deps
    assert "DEPENDENCY_MISSING: bash>=4" in deps.stdout and protocol in deps.stdout and "pm-monitor.sh" in deps.stdout
    print("PASS: dependency check names both consumers")
    # No runtime, backend or dispatch helper is available.
    for entry in ("spawn-worker.sh", "orca-supervised-register.sh", "orca-wave-prepare.sh"):
        (root / entry).symlink_to(scripts / entry)
        result = run(entry)
        assert result.returncode == 64 and "bash 4+" in result.stderr, result
        print("PASS:", entry)


if __name__ == "__main__":
    old_bash, modern_bash = sys.argv[1:]
    for bash, old in ((old_bash, True), (modern_bash, False)):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if old:
                (root / "dirname").symlink_to("/usr/bin/dirname")
            script = Path(__file__).resolve().with_name("orca-supervised-protocol.sh")
            (root / script.name).symlink_to(script)
            check(bash, old, root)
