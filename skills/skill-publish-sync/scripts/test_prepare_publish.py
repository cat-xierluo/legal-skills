"""离线准备回归。需要支持 worktree add --orphan 的 Git，无需提交或发布。"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

import yaml


PLATFORMS = ("clawhub", "skillhub", "lenovo")
LOCAL = ["config/allowlist-" + p + ".yaml" for p in PLATFORMS] + ["config/sync-records.yaml"]
PUBLIC = ["SKILL.md", "docs/short note.md", "config/.env.example", "data/test.db.example"] + [s.replace(".yaml", ".example.yaml") for s in LOCAL]


class PreparePublish(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        home = self.root / "home"
        home.mkdir()
        self.env = dict(HOME=str(home), TMPDIR=str(self.root), PATH="/usr/bin:/bin",
                        GIT_CONFIG_NOSYSTEM="1", LC_ALL="C", PYTHONPATH=os.environ.get("PYTHONPATH", ""))
        self.script = self.root / "runner/scripts/prepare-publish.sh"
        self.script.parent.mkdir(parents=True)
        source = Path(__file__).with_name(self.script.name).read_text(encoding="utf-8")
        # 仅把固定发布目录移到本次夹具，避免碰到外部同名目录。
        self.assertEqual(source.count('TEMP_DIR="/tmp/'), 1)
        self.script.write_text(source.replace('TEMP_DIR="/tmp/', 'TEMP_DIR="$PWD/'), encoding="utf-8")
        config = self.root / "runner/config"
        config.mkdir()
        for platform in PLATFORMS[1:]:
            (config / f"allowlist-{platform}.yaml").write_text(
                "demo:\n  display_name: demo-display\n", encoding="utf-8")

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True)

    def fixture(self, base, tracked=True):
        base.mkdir(parents=True, exist_ok=True)
        for name in PUBLIC + LOCAL + ["archive/note.md", "draft.txt"]:
            dest = base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("---\nname: demo\n---\n" if name == "SKILL.md" else "fixture\n")
        if tracked:
            self.git(base, "update-index", "--add", "--", *PUBLIC)
            (base / "docs/short note.md").write_text("edited\n")
        return base

    def prepare(self, base, platform="clawhub", error=None):
        result = subprocess.run(["bash", str(self.script), "--platform", platform, str(base)],
                                cwd=self.root, env=self.env, text=True, capture_output=True)
        out = self.root / f"{platform}-publish-{base.name}"
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertNotIn("rsync 模式", result.stdout)
            self.assertNotIn(str(out), result.stdout.splitlines())
            return
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines()[-1], str(out))
        self.assertEqual(sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()),
                         sorted(PUBLIC))
        spec = (out / "SKILL.md").read_text()
        self.assertEqual('displayName: "demo-display"' in spec, platform != "clawhub")
        self.assertNotIn("displayName", (self.root / base / "SKILL.md").read_text())
        return out

    def test_worktrees(self):
        repo, linked = self.root / "ordinary repo", self.root / "linked repo"
        self.git(self.root, "init", "-q", str(repo))
        self.git(repo, "worktree", "add", "-q", "--orphan", "-b", "demo", str(linked))
        self.assertTrue((linked / ".git").is_file())
        for tree in (repo, linked):
            (tree / ".gitignore").write_text("**/config/*.yaml\n!**/config/*.example.yaml\n")
            skill = self.fixture(tree / "nested folder/skills/demo")
            for platform in PLATFORMS:
                with self.subTest(tree=tree.name, platform=platform):
                    out = self.prepare(skill.relative_to(self.root), platform)
                    self.assertEqual((out / "docs/short note.md").read_text(), "edited\n")

    def test_nested_repository_root(self):
        self.git(self.root, "init", "-q", "outer")
        repo = self.root / "outer/demo"
        self.git(self.root, "init", "-q", str(repo))
        self.prepare(self.fixture(repo))

    def test_linked_inside_another_repository(self):
        self.git(self.root, "init", "-q", "outer")
        self.git(self.root, "init", "-q", "inner")
        nested = self.root / "outer/linked [copy]"
        self.git(self.root / "inner", "worktree", "add", "-q", "--orphan", "-b", "nested", str(nested))
        self.prepare(self.fixture(nested / "pack [old]/demo"))

    def test_tracked_local_files(self):
        self.git(self.root, "init", "-q", "repo")
        skill = self.fixture(self.root / "repo/demo")
        self.git(skill, "update-index", "--add", "--", *LOCAL, "archive/note.md")
        self.prepare(skill)

    def test_sensitive_paths_match_in_linked_and_standalone(self):
        sensitive = [".env", "config/.env", "test.db", "data/test.sqlite", "nested/logs/trace.txt", "nested/private.db/secret.txt"]
        self.git(self.root, "init", "-q", "repo")
        self.git(self.root / "repo", "worktree", "add", "-q", "--orphan", "-b", "sensitive", str(self.root / "linked"))
        for base, tracked in ((self.root / "linked/demo", True), (self.root / "standalone/demo", False)):
            skill = self.fixture(base, tracked=tracked)
            for name in sensitive:
                path = skill / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("placeholder\n")
            if tracked:
                self.git(skill, "update-index", "--add", "--", *sensitive)
                for name in sensitive:
                    (skill / name).write_text("modified secret\n")
            else:
                (skill / ".gitignore").write_text("draft.txt\n.gitignore\n")
            with self.subTest(tracked=tracked):
                out = self.prepare(skill)
                for name in sensitive:
                    self.assertFalse((out / name).exists(), name)

    def test_allowlist_quoted_and_multiline_display_is_lossless(self):
        self.git(self.root, 'init', '-q', 'repo')
        skill = self.fixture(self.root / 'repo/demo')
        display = '合成 "引号"\n第二行\\内容'
        config = self.root / 'runner/config/allowlist-lenovo.yaml'
        config.write_text(yaml.safe_dump({'demo': {'display_name': display, 'slug': 'demo'}}, allow_unicode=True), encoding='utf-8')
        result = subprocess.run(['bash', str(self.script), '--platform', 'lenovo', str(skill)],
                                cwd=self.root, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.root / 'lenovo-publish-demo/SKILL.md'
        metadata = yaml.safe_load(out.read_text().split('---', 2)[1])
        self.assertEqual(metadata['displayName'], display)
        self.assertEqual(metadata['slug'], 'demo')

    def test_yaml_dependency_failures_are_actionable_at_both_entries(self):
        self.git(self.root, 'init', '-q', 'repo')
        skill = self.fixture(self.root / 'repo/demo')
        shadow = self.root / 'shadow'
        shadow.mkdir()
        env = {**self.env, 'PYTHONPATH': str(shadow), 'PYTHONDONTWRITEBYTECODE': '1'}
        batch = Path(__file__).with_name('push-lenovo-batch.sh')
        for module in ("raise ImportError('missing fixture')\n",
                       "def safe_load(value):\n    raise AttributeError('incompatible fixture')\n"):
            (shadow / 'yaml.py').write_text(module)
            commands = [
                ['bash', str(self.script), '--platform', 'lenovo', str(skill)],
                ['bash', str(batch), '--help'],
            ]
            for command in commands:
                with self.subTest(module=module, command=command):
                    result = subprocess.run(command, cwd=self.root, env=env, text=True, capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('PyYAML 缺失或不兼容', result.stderr)
                    self.assertIn('python3 -m pip install', result.stderr)
                    self.assertNotIn('Traceback', result.stderr)
            # ClawHub 准备不需要解析 YAML。
            result = subprocess.run(['bash', str(self.script), '--platform', 'clawhub', str(skill)],
                                    cwd=self.root, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_untracked_entry(self):
        self.git(self.root, "init", "-q", "repo")
        skill = self.fixture(self.root / "repo/demo", tracked=False)
        self.git(skill, "update-index", "--add", "--", "docs/short note.md")
        self.prepare(skill, error="缺少技能入口")

    def test_untracked_target(self):
        self.git(self.root, "init", "-q", "repo")
        skill = self.fixture(self.root / "repo/demo")
        (skill / "docs").rename(skill / "other")
        (skill / "docs").symlink_to("other", target_is_directory=True)
        self.prepare(skill, error="符号链接")

    def test_standalone(self):
        skill = self.fixture(self.root / "standalone/demo", tracked=False)
        (skill / ".gitignore").write_text("draft.txt\n.gitignore\n")
        self.prepare(skill)

    def test_broken_marker(self):
        skill = self.fixture(self.root / "broken/demo", tracked=False)
        (skill.parent / ".git").write_text("gitdir: absent\n")
        self.prepare(skill, error="工作树根目录无法确认")

    def test_partial_list_failure(self):
        self.git(self.root, "init", "-q", "repo")
        skill = self.fixture(self.root / "repo/demo")
        stub = self.root / "git"
        stub.write_text("#!/bin/sh\ncase \" $* \" in\n"
                        "  *' ls-files '*) printf 'SKILL.md\\000'; exit 1;;\n"
                        "  *) PATH=/usr/bin:/bin exec git \"$@\";;\nesac\n")
        stub.chmod(0o700)
        self.env["PATH"] = str(self.root) + ":" + self.env["PATH"]
        self.prepare(skill, error="Git 跟踪清单读取失败")
        self.assertFalse((self.root / "clawhub-publish-demo/SKILL.md").exists())


if __name__ == "__main__":
    unittest.main()
