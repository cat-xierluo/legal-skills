"""Exercise the opt-in template in a disposable checkout, without building the skill."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class CargoTargetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="cargo paths ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        scripts = self.root / "scripts"
        scripts.mkdir()
        templates = Path(__file__).resolve().parent.parent / "templates"
        for name in ("cargo-shared.sh", "rustc-worktree.sh"):
            shutil.copy2(templates / name, scripts / name)
        self.target = self.root / ".local" / "cargo-target"

    def invoke(self, target):
        env = dict(os.environ, CARGO_TARGET_DIR=str(target))
        env.pop("CARGO_BUILD_BUILD_DIR", None)
        return subprocess.run(
            ["./scripts/cargo-shared.sh", "sh", "-c", 'printf "%s" "$CARGO_TARGET_DIR"'],
            env=env, cwd=self.root, capture_output=True, text=True, check=False,
        )

    def reject(self, target):
        result = self.invoke(target)
        self.assertEqual(result.returncode, 2, result)
        self.assertEqual(result.stdout, "")

    def test_before_first_build(self):
        for alias in ("./.local/cargo-target/", ".local//./cargo-target", "scripts/../.local/cargo-target"):
            with self.subTest(alias=alias):
                self.reject(alias)
        self.assertFalse(self.target.exists())

    def test_existing_cache_aliases(self):
        self.target.mkdir(parents=True)
        (self.root / "link").symlink_to(self.target)
        (self.root / "parent").symlink_to(self.target.parent)
        for alias in ("link", "parent/cargo-target", "parent/../.local/cargo-target", str(self.target) + "/."):
            with self.subTest(alias=alias):
                self.reject(alias)

    def test_uncertain_path(self):
        (self.root / "cycle").symlink_to("cycle")
        self.reject("cycle/out")

    def test_separate_target(self):
        path = self.root / "isolated build"
        for exists in (False, True):
            if exists:
                path.mkdir()
            result = self.invoke(path.name)
            self.assertEqual(result.returncode, 0, result)
            self.assertEqual(result.stdout, str(path))
            self.assertEqual(path.exists(), exists)


if __name__ == "__main__":
    unittest.main()
