"""Offline synthetic source-selection and archive contract tests."""
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from io import BytesIO

ROOT = Path(__file__).resolve().parents[3]
VERIFY = Path(__file__).with_name("verify-release-source.sh")
SAMPLES = {
    f"skills/{name}/config/.env.example"
    for name in ("legal-ocr", "patent-download", "pdf-processor", "tingwu-asr", "video-screenshot")
}


class SourceContract(unittest.TestCase):
    def run_git(self, root, *args):
        return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL).decode().strip()

    def test_checked_in_public_template_exceptions(self):
        paths = subprocess.check_output(["git", "-C", str(ROOT), "archive", "HEAD", "--worktree-attributes"])
        with tarfile.open(fileobj=BytesIO(paths)) as archive:
            names = {name for name in archive.getnames() if Path(name).name.startswith(".env")}
        self.assertEqual(names, SAMPLES)

    def test_unknown_and_real_env_remain_excluded(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.run_git(root, "init")
            (root / ".gitattributes").write_bytes((ROOT / ".gitattributes").read_bytes())
            files = SAMPLES | {"skills/legal-ocr/config/.env", "skills/legal-ocr/config/.env.local",
                               "skills/unknown/config/.env.example", "skills/legal-ocr/config/.env.example.bak"}
            for name in files:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("synthetic placeholder")
            self.run_git(root, "add", ".")
            self.run_git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")
            data = subprocess.check_output(["git", "-C", str(root), "archive", "HEAD"])
            with tarfile.open(fileobj=BytesIO(data)) as archive:
                self.assertEqual({name for name in archive.getnames()
                                  if Path(name).name.startswith(".env")}, SAMPLES)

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
