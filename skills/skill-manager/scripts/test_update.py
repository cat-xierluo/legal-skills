"""Run update.sh against disposable installs. The child PATH contains no real git."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


GIT_STUB = """#!/bin/bash
name=${PWD##*/}
printf '%s %s\\n' "$name" "$*" >> "$HOME/calls"
case "$1" in
    fetch) [ "$name" != fetch-fail ] || exit 10 ;;
    rev-parse)
        case "$2" in
            HEAD)
                if [ -f .git/pulled ]; then
                    [ "$name" != readback-fail ] || exit 11
                    echo new
                else
                    echo old
                fi ;;
            '@{u}')
                [ "$name" != no-upstream ] || exit 12
                if [ "$name" = current ]; then echo old; else echo new; fi ;;
            *) exit 13 ;;
        esac ;;
    pull)
        [ "$name" != pull-fail ] || exit 14
        [ "$name" != unchanged ] || exit 0
        /bin/cp .git/next SKILL.md || exit 15
        : > .git/pulled ;;
    *) exit 16 ;;
esac
"""


class UpdateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="update test ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.skills = self.home / "agent" / "skills"
        self.skills.mkdir(parents=True)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        for tool in ("awk", "dirname", "basename", "readlink"):
            (self.bin / tool).symlink_to(shutil.which(tool))
        (self.bin / "python3").symlink_to(sys.executable)
        git = self.bin / "git"
        git.write_text(GIT_STUB)
        git.chmod(0o700)
        scripts = self.home / "manager" / "scripts"
        scripts.mkdir(parents=True)
        for name in ("update.sh", "target.sh", "record.py"):
            shutil.copyfile(Path(__file__).with_name(name), scripts / name)
        self.update = scripts / "update.sh"
        self.registry = self.home / "registry.json"
        self.entries = {}
        self.calls = self.home / "calls"
        self.calls.touch()

    def install(self, name, old='"1.2.3"', new="'1.2.4'"):
        path = self.skills / name
        (path / ".git").mkdir(parents=True)
        (path / "SKILL.md").write_text(f"---\nversion: {old}\n---\nversion: 8.8.8\n")
        (path / ".git" / "next").write_text(f"---\nmetadata:\n  version: {new}\n---\n")
        self.entries[name] = {"current_version": "before", "last_updated": "before"}
        return path

    def invoke(self, *args):
        before = json.dumps(self.entries)
        self.registry.write_text(before)
        proc = subprocess.run(
            ["/bin/bash", str(self.update), *args], cwd=self.home, timeout=10,
            env={"HOME": str(self.home), "PATH": str(self.bin),
                 "SKILL_MANAGER_TARGET_DIR": str(self.skills.parent),
                 "SKILL_MANAGER_REGISTRY": str(self.registry)},
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        if args and proc.returncode:
            self.assertEqual(self.registry.read_text(), before)
        return proc.returncode, proc.stdout

    def test_versions_and_registration(self):
        for i, (old, new) in enumerate([('"1.2.3"', "'1.2.4'"), ("'1.2.3'", "1.2.4"), ("1.2.3", '"1.2.4"')]):
            name = f"ok-{i}"
            self.install(name, old, new)
            code, output = self.invoke(name)
            self.assertEqual(code, 0, output)
            self.assertIn("1.2.3 → 1.2.4", output)
            entry = json.loads(self.registry.read_text())[name]
            self.assertEqual((entry["installed_version"], entry["current_version"]), ("1.2.3", "1.2.4"))
            self.assertNotEqual(entry["last_updated"], "before")

    def test_missing_version_ignores_body_example(self):
        path = self.install("unversioned")
        (path / ".git" / "next").write_text("---\nname: unversioned\n---\nversion: 8.8.8\n")
        code, output = self.invoke("unversioned")
        self.assertEqual(code, 0, output)
        self.assertIn("1.2.3 → 未知", output)
        self.assertNotIn("8.8.8", self.registry.read_text())

    def test_failure_never_registers(self):
        for name in ("fetch-fail", "pull-fail", "no-upstream", "unchanged", "readback-fail"):
            with self.subTest(name=name):
                self.install(name)
                code, output = self.invoke(name)
                self.assertNotEqual(code, 0, output)
                for message in ("已更新", "已是最新", "更新完成"):
                    self.assertNotIn(message, output)
                self.assertIn(name + " fetch", self.calls.read_text())
        self.assertNotIn("fetch-fail pull", self.calls.read_text())
        self.assertIn("pull-fail pull", self.calls.read_text())

    def test_current(self):
        self.install("current")
        code, output = self.invoke("current")
        self.assertEqual(code, 0, output)
        self.assertIn("已是最新", output)
        self.assertNotIn("pull", self.calls.read_text())
        self.assertEqual(json.loads(self.registry.read_text()), self.entries)

    def test_static_and_link(self):
        static = self.skills / "static"
        static.mkdir()
        (static / "SKILL.md").write_text("keep")
        source = self.install("linked")
        source.rename(self.home / "source")
        source.symlink_to(self.home / "source")
        original = (source / "SKILL.md").read_bytes()
        self.assertNotEqual(self.invoke("static")[0], 0)
        self.assertEqual(self.invoke("linked")[0], 0)
        self.assertNotEqual(self.invoke("linked/")[0], 0)
        code, output = self.invoke()
        self.assertEqual(code, 0, output)
        self.assertNotIn("更新完成", output)
        self.assertEqual(self.calls.read_text(), "")
        self.assertEqual((static / "SKILL.md").read_text(), "keep")
        self.assertTrue(source.is_symlink())
        self.assertEqual((source / "SKILL.md").read_bytes(), original)

    def test_batch_continues_and_reports_failure(self):
        for name in ("fetch-fail", "pull-fail", "success"):
            self.install(name)
        code, output = self.invoke()
        self.assertNotEqual(code, 0, output)
        self.assertNotIn("更新完成", output)
        registry = json.loads(self.registry.read_text())
        for name in ("fetch-fail", "pull-fail"):
            self.assertEqual(registry[name]["last_updated"], "before")
        self.assertEqual(registry["success"]["current_version"], "1.2.4")


if __name__ == "__main__":
    unittest.main()
