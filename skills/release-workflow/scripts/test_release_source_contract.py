"""Offline synthetic source-selection contract tests."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
VERIFY = Path(__file__).with_name("verify-release-source.sh")


class SourceContract(unittest.TestCase):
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
