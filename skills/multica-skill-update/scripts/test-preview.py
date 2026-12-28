"""Offline CLI checks for plan and update --dry-run. Uses only the standard library."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("sync_skills.py")
VALID = {"name": "good", "source": "github", "url": "https://example.invalid/repo"}
DISABLED = {"name": "off", "enabled": False}
INVALID = [
    {"name": "no-url", "source": "github"},
    dict(VALID, name="bad-policy", on_conflict="unknown"),
    {"name": "absent", "source": "file", "url": "absent.zip"},
    {"name": "wrong-type", "source": "file", "url": "text.txt"},
]


def check(root, mode, data, status, *expected, options=()):
    manifest = root / "sample.json"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    result = subprocess.run(
        ["python3", "-I", "-B", "-S", str(SCRIPT), "--manifest", str(manifest), *mode, *options],
        cwd=root, env={"HOME": str(root), "PATH": str(root), "TMPDIR": str(root)},
        capture_output=True, text=True, timeout=10,
    )
    assert not (root / "called").exists(), "preview executed the CLI"
    assert result.returncode == status, result
    assert result.stdout.count("=== 同步报告 ===") == (0 if status == 2 else 1), result
    for fragment in expected:
        assert fragment in result.stdout + result.stderr, (fragment, result)
    if status != 2:
        assert "imported: 0 (created 0, updated 0)" in result.stdout
    print("PASS:", *mode, "exit", status, expected[0])


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "python3").symlink_to(sys.executable)
    cli = root / "multica"
    cli.write_text('#!/bin/sh\n: > "$HOME/called"\nexit 99\n', encoding="utf-8")
    cli.chmod(0o700)
    (root / "text.txt").touch()
    for mode in (("--mode", "plan"), ("--mode", "update", "--dry-run")):
        check(root, mode, {"skills": [VALID, DISABLED]}, 0, "failed: 0", "disabled 1", "[dry-run]")
        check(root, mode, {"skills": [INVALID[0], DISABLED]}, 1, "no-url: 缺少 url", "failed: 1", "disabled 1")
        check(root, mode, {"skills": [*INVALID, VALID, DISABLED]}, 1, "failed: 4", "disabled 1",
              "no-url: 缺少 url", "bad-policy: 非法", "absent: 本地路径不存在", "wrong-type: 本地文件需为", "[dry-run]")
        check(root, mode, {"skills": [*INVALID, dict(VALID, category="keep")]}, 0,
              "过滤，1 条", "failed: 0", options=("--category", "keep"))
        check(root, mode, {"skills": {}}, 2, "manifest 结构错误")
        check(root, mode, {"skills": [VALID]}, 2, "指定的路径不存在", options=("--multica-bin", "missing"))
