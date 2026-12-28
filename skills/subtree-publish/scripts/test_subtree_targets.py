"""Exercise the entry points against a synthetic registry with no Git or gh on PATH."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parent
PUSH = "subtree-push.sh"
RELEASE = "create-release.sh"
STUBS = r"""
jq() {
  if [[ "$TEST_JQ_FAIL" == yes && "$*" == *"--arg name"* ]]; then return 92; fi
  command jq "$@"
}
git() {
  echo "git $*" >> calls
  case "$*" in
    "remote") return 0 ;;
    "remote add "*) return 0 ;;
    "diff --name-only "*) echo "skills/demo/file.py" ;;
    "remote get-url --push --all "*) printf '%s\n' "$TEST_REMOTE" ;;
    "subtree push "*) return 0 ;;
    *) return 90 ;;
  esac
}
gh() {
  echo "gh $*" >> calls
  if [[ "$1 $2" == "repo create" ]]; then return 0; fi
  if [[ "$1 $2" == "release list" && -n "$TEST_TAG" ]]; then
    echo "$TEST_TAG"
    return 0
  fi
  return 91
}
source "$0"
"""


class TargetTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=SCRIPTS)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.tools = self.root / "bin"
        self.tools.mkdir()
        for tool in ("dirname", "jq", "grep", "head", "sed", "tr"):
            (self.tools / tool).symlink_to(shutil.which(tool))
        package = self.root / "skills" / "subtree-publish"
        self.scripts = package / "scripts"
        self.scripts.mkdir(parents=True)
        for script in (PUSH, RELEASE, "subtree-target.sh"):
            shutil.copyfile(SCRIPTS / script, self.scripts / script)
        (package / "SKILL.md").touch()
        project = self.root / "skills" / "demo"
        project.mkdir()
        (project / "SKILL.md").write_text("version: 1.0.0\ndescription: Example\n")
        self.registry = package / "config" / "subtree-skills.json"
        self.registry.parent.mkdir()
        self.calls = self.root / "calls"

    def invoke(self, script, *args, remote="https://github.com/sample/demo.skill.git", tag="", fail_jq=False):
        self.calls.write_text("")
        return subprocess.run(
            ["/bin/bash", "--noprofile", "--norc", "-c", STUBS, str(self.scripts / script), *args],
            cwd=self.root, capture_output=True, text=True,
            env={"HOME": str(self.root), "TMPDIR": str(self.root), "PATH": str(self.tools),
                 "TEST_REMOTE": remote, "TEST_TAG": tag, "TEST_JQ_FAIL": "yes" if fail_jq else "no"},
        )

    def test_push_and_release_preview_agree(self):
        for entry, repo in [({"name": "demo"}, "demo.skill"),
                            ({"name": "demo", "repo": "custom", "remote": "mirror"}, "custom")]:
            self.registry.write_text(json.dumps({"org": "sample", "skills": [entry]}))
            for script in (PUSH, RELEASE):
                with self.subTest(script=script, repo=repo):
                    result = self.invoke(script, "demo", "--dry-run")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(f"sample/{repo}", result.stdout)
                    self.assertEqual(self.calls.read_text(), "")

    def test_invalid_registry_stops_before_git_or_gh(self):
        for raw in [
            None, "{", '{"skills":[{"name":"demo"}]}', '{"org":" ","skills":[]}',
            '{"org":"sample"}', '{"org":"sample","skills":[{"name":"demo","repo":null}]}',
            '{"org":"sample","skills":[{"name":"demo","remote":" "}]}',
            '{"org":"sample","skills":{}}', '{"org":"sample","skills":[{"name":"demo","repo":""}]}',
            '{"org":"sample","skills":[{"name":"demo"},{"name":"demo"}]}',
        ]:
            if raw is not None:
                self.registry.write_text(raw)
            for script, name in [(PUSH, "demo"), (PUSH, "--auto"), (RELEASE, "demo")]:
                with self.subTest(script=script, name=name, raw=raw):
                    args = (name, "--dry-run") if script == RELEASE else (name,)
                    result = self.invoke(script, *args)
                    self.assertNotEqual(result.returncode, 0)
                    if raw and '"skills":{}' in raw:
                        self.assertIn("skills", result.stderr)
                    self.assertEqual(self.calls.read_text(), "")

    def test_unregistered_name_is_not_a_default_target(self):
        self.registry.write_text('{"org":"sample","skills":[]}')
        for script in (PUSH, RELEASE):
            result = self.invoke(script, "demo", "--dry-run")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(self.calls.read_text(), "")

    def test_failed_mapping_query_never_uses_default(self):
        self.registry.write_text('{"org":"sample","skills":[{"name":"demo","repo":"custom"}]}')
        for script in (PUSH, RELEASE):
            with self.subTest(script=script):
                result = self.invoke(script, "demo", "--dry-run", fail_jq=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("sample/demo.skill", result.stdout)
                self.assertEqual(self.calls.read_text(), "")

    def test_setup_uses_registered_default(self):
        self.registry.write_text('{"org":"sample","skills":[{"name":"demo"}]}')
        result = self.invoke(PUSH, "demo", "--setup")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls.read_text()
        self.assertIn("gh repo create sample/demo.skill --public", calls)
        self.assertIn("git remote add demo-standalone https://github.com/sample/demo.skill.git", calls)
        self.assertIn("git subtree push --prefix=skills/demo demo-standalone main", calls)

    def test_release_lookup_failure_or_existing_tag_stops_before_creation(self):
        self.registry.write_text('{"org":"sample","skills":[{"name":"demo","repo":"custom"}]}')
        for tag, expected in [("", 91), ("v1.0.0", 0)]:
            with self.subTest(tag=tag):
                result = self.invoke(RELEASE, "demo", tag=tag)
                self.assertEqual(result.returncode, expected, result.stderr)
                calls = self.calls.read_text().splitlines()
                self.assertEqual(len(calls), 1)
                self.assertIn("gh release list --repo sample/custom ", calls[0])

    def test_push_verifies_the_effective_destination(self):
        self.registry.write_text('{"org":"sample","skills":[{"name":"demo","repo":"custom","remote":"mirror"}]}')
        for name in ("demo", "--auto"):
            for remote, allowed in [("git@github.com:sample/custom.git", True),
                                    ("https://github.com/sample/custom", True),
                                    ("ssh://git@github.com/sample/custom.git", True),
                                    ("", False),
                                    ("https://github.com/sample/wrong.git", False),
                                    ("https://github.com/other/custom.git", False),
                                    ("https://github.com/sample/custom.git\nhttps://github.com/other/custom", False)]:
                with self.subTest(name=name, remote=remote):
                    result = self.invoke(PUSH, name, remote=remote)
                    self.assertEqual(result.returncode == 0, allowed, result.stderr)
                    self.assertEqual("git subtree push --prefix=skills/demo mirror main" in self.calls.read_text(), allowed)


if __name__ == "__main__":
    unittest.main()
