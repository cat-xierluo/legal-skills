"""Offline synthetic source-selection contract tests."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
VERIFY = Path(__file__).with_name("verify-release-source.sh")


class SourceContract(unittest.TestCase):
    def test_real_synthetic_git_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "SOURCE_REF": ""}

            def git(*args, input=None):
                return subprocess.run(["git", *args], cwd=root, env=env, input=input,
                                      capture_output=True, text=True, check=True).stdout.strip()

            def verify(tag, expected, source=""):
                result = subprocess.run(["bash", str(VERIFY), tag], cwd=root,
                                        env={**env, "SOURCE_REF": source}, capture_output=True, text=True)
                self.assertEqual(result.returncode, expected, result.stderr)
                return result.stdout

            git("init", "-q")
            stream = ("commit refs/heads/main\ncommitter Fixture <fixture@example.invalid> 1700000000 +0000\n"
                      "data 9\nsynthetic\nM 100644 inline skills/demo/file\ndata 4\nbase\n\ndone\n")
            git("fast-import", "--quiet", input=stream)
            git("symbolic-ref", "HEAD", "refs/heads/main")
            git("read-tree", "HEAD")
            git("checkout-index", "-a")
            head = git("rev-parse", "HEAD")
            git("tag", "v2099.01.01")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "tag", "-a", "v2099.01.02", "-m", "synthetic")
            for tag in ("v2099.01.01", "v2099.01.02"):
                self.assertEqual(verify(tag, 0), "SOURCE_REF=" + head + "\n")
                verify(tag, 0, head)
            verify("v2099.01.03", 1)
            verify("v2099.01.01", 1, "0" * 40)
            (root / "skills/demo/file").write_text("modified")
            verify("v2099.01.01", 1)
            (root / "skills/demo/file").write_text("base")
            (root / "skills/demo/new").write_text("untracked")
            verify("v2099.01.01", 1)
            (root / "skills/demo/new").unlink()
            stream = ("commit refs/heads/main\ncommitter Fixture <fixture@example.invalid> 1700000001 +0000\n"
                      f"data 6\nsecond\nfrom {head}\nM 100644 inline skills/demo/file\ndata 4\nnext\n\ndone\n")
            git("fast-import", "--quiet", input=stream)
            verify("v2099.01.01", 1)

    def test_source_binding(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            # Model git's tag, HEAD and status results without creating any tag.
            fake = root / "git"
            fake.write_text("""#!/bin/sh
case "$1" in
check-ref-format) [ "$2" = refs/tags/v2099.01.01 ];;
rev-parse)
 case "$*" in
 *refs/tags/*) [ -n "$FAKE_TAG" ] && printf '%s\\n' "$FAKE_TAG";;
 *HEAD*) printf '%s\\n' "$FAKE_HEAD";;
 *) exit 1;;
 esac;;
status) [ "${STATUS_FAIL:-0}" = 0 ] && printf '%s' "${FAKE_STATUS:-}";;
*) exit 1;;
esac
""")
            fake.chmod(0o755)
            env = {**os.environ, "PATH": str(root) + os.pathsep + os.environ["PATH"],
                   "FAKE_TAG": "a" * 40, "FAKE_HEAD": "a" * 40, "SOURCE_REF": ""}
            for changes, expected in [
                ({}, 0), ({"FAKE_TAG": ""}, 1), ({"FAKE_HEAD": "b" * 40}, 1),
                ({"FAKE_STATUS": " M skills/demo/file"}, 1), ({"STATUS_FAIL": "1"}, 1),
                ({"SOURCE_REF": "c" * 40}, 1),
            ]:
                with self.subTest(changes=changes):
                    result = subprocess.run(["bash", str(VERIFY), "v2099.01.01"],
                                            env={**env, **changes}, capture_output=True, text=True)
                    self.assertEqual(result.returncode, expected)
                    if expected == 0:
                        self.assertEqual(result.stdout, "SOURCE_REF=" + "a" * 40 + "\n")
            result = subprocess.run(["bash", str(VERIFY), "invalid-tag"],
                                    env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)

    def test_workflow_checked_source_before_build_and_upload(self):
        text = (ROOT / ".github/workflows/release.yml").read_text()
        points = ["ref: refs/tags/", "Verify exact release source", "Build skill zips",
                  "Build expert-suite zips", "Recheck release source before upload", "Create release & upload"]
        positions = [text.index(point) for point in points]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('>> "${GITHUB_ENV}"', text)


if __name__ == "__main__":
    unittest.main()
