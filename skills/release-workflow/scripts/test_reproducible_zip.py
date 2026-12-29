#!/usr/bin/env python3
"""Offline ZIP reproducibility regressions with anonymous synthetic Git objects."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile


SCRIPTS = Path(__file__).resolve().parent
HELPER = SCRIPTS / "reproducible_zip.py"


def run(command, *, cwd=None, env=None, mask=None, input_data=None):
    result = subprocess.run(command, cwd=cwd, env=env, input=input_data, capture_output=True,
                            preexec_fn=(lambda: os.umask(mask)) if mask is not None else None)
    if result.returncode:
        raise AssertionError(f"{command!r} exit={result.returncode}\n{result.stdout.decode(errors='replace')}\n{result.stderr.decode(errors='replace')}")
    return result


class ReproducibleZipTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="release-zip-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.env = {"PATH": os.defpath, "HOME": str(self.root), "GIT_CONFIG_NOSYSTEM": "1",
                    "PYTHONDONTWRITEBYTECODE": "1", "LC_ALL": "C"}

    def test_different_order_timestamps_modes_and_timezone_preserve_contents(self):
        outputs = []
        files = [("中文.txt", b"utf8"), ("nested/start.sh", b"#!/bin/sh\nexit 0\n"), ("nested/readme", b"plain")]
        for index, (timezone, mask) in enumerate((("UTC", 0o022), ("Pacific/Honolulu", 0o077))):
            stage = self.root / str(index) / "sample"
            for relative, data in files[::1 if index == 0 else -1]:
                file = stage / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
                file.chmod(0o711 if relative.endswith(".sh") else 0o600)
                os.utime(file, (1000000000 + index * 10000, 1000000000 + index * 10000))
            output = self.root / f"output-{index}.zip"
            run([sys.executable, "-B", str(HELPER), str(stage), str(output)],
                env={**self.env, "TZ": timezone}, mask=mask)
            outputs.append(output)
        self.assertEqual(outputs[0].read_bytes(), outputs[1].read_bytes())
        alternative = shutil.which("python3", path=os.defpath)
        if alternative and Path(alternative).resolve() != Path(sys.executable).resolve():
            cross_python = self.root / "other-python.zip"
            run([alternative, "-B", str(HELPER), str(self.root / "0/sample"), str(cross_python)],
                env={**self.env, "TZ": "Asia/Tokyo"}, mask=0o027)
            self.assertEqual(outputs[0].read_bytes(), cross_python.read_bytes())
        with zipfile.ZipFile(outputs[0]) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(), sorted(archive.namelist(), key=lambda value: value.encode("utf-8")))
            self.assertEqual(archive.read("sample/中文.txt"), b"utf8")
            self.assertEqual(archive.read("sample/nested/readme"), b"plain")
            self.assertEqual((archive.getinfo("sample/nested/start.sh").external_attr >> 16) & 0o777, 0o755)
            self.assertEqual((archive.getinfo("sample/nested/readme").external_attr >> 16) & 0o777, 0o644)
            self.assertTrue(all(item.date_time == (1980, 1, 1, 0, 0, 0) for item in archive.infolist()))
            self.assertTrue(all(item.compress_type == zipfile.ZIP_STORED for item in archive.infolist()))
        extracted = self.root / "extracted"
        run(["unzip", "-q", str(outputs[0]), "-d", str(extracted)], env=self.env)
        self.assertTrue((extracted / "sample/nested/start.sh").stat().st_mode & stat.S_IXUSR)
        self.assertEqual((extracted / "sample/中文.txt").read_bytes(), b"utf8")
        (self.root / "0/sample/nested/readme").write_bytes(b"changed")
        modified = self.root / "changed.zip"
        run([sys.executable, "-B", str(HELPER), str(self.root / "0/sample"), str(modified)], env=self.env)
        self.assertNotEqual(outputs[0].read_bytes(), modified.read_bytes())

    def test_internal_symlink_is_followed_but_escape_and_cycles_are_blocked(self):
        root = self.root / "sample"
        root.mkdir()
        (root / "file.txt").write_text("inside", encoding="utf-8")
        (root / "alias.txt").symlink_to("file.txt")
        out = self.root / "safe.zip"
        run([sys.executable, "-B", str(HELPER), str(root), str(out)], env=self.env)
        with zipfile.ZipFile(out) as archive:
            self.assertEqual(archive.read("sample/alias.txt"), b"inside")
        (root / "escape").symlink_to(self.root)
        existing = self.root / "bad.zip"
        existing.write_bytes(b"previous asset")
        result = subprocess.run([sys.executable, "-B", str(HELPER), str(root), str(existing)],
                                env=self.env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(existing.read_bytes(), b"previous asset")
        self.assertEqual(list(self.root.glob(".reproducible-zip-*")), [])
        (root / "escape").unlink()
        (root / "loop").symlink_to(root)
        result = subprocess.run([sys.executable, "-B", str(HELPER), str(root), str(self.root / "bad2.zip")],
                                env=self.env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        (root / "loop").unlink()
        (root / "self-link").symlink_to("self-link")
        result = subprocess.run([sys.executable, "-B", str(HELPER), str(root), str(self.root / "bad3.zip")],
                                env=self.env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"Traceback", result.stderr)
        result = subprocess.run([sys.executable, "-B", str(HELPER), str(root), str(root / "file.txt")],
                                env=self.env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((root / "file.txt").read_text(encoding="utf-8"), "inside")

    def test_both_builders_reproduce_anonymous_git_candidate(self):
        repo = self.root / "repo"
        repo.mkdir()
        run(["git", "init", "-q", "--initial-branch=main", str(repo)], env=self.env)
        script_dir = repo / "skills/release-workflow/scripts"
        script_dir.mkdir(parents=True)
        needed = ("build-zips.sh", "build-suite-zips.sh", "reproducible_zip.py",
                  "validate-expert-suites.py", "legacy_assets.py", "stage-suite-readme.py")
        files = {f"skills/release-workflow/scripts/{name}": (SCRIPTS / name).read_bytes() for name in needed}
        files.update({
            ".gitattributes": b"skills/alpha-skill/excluded.txt export-ignore\n",
            "skills/alpha-skill/SKILL.md": b"---\nname: alpha-skill\nlicense: MIT\n---\n# Alpha\n",
            "skills/alpha-skill/CHANGELOG.md": b"# Log\n\n## [1.2.3] - 2026-01-01\n",
            "skills/alpha-skill/LICENSE.txt": b"MIT License\n",
            "skills/alpha-skill/excluded.txt": b"not in archive\n",
            "skills/alpha-skill/scripts/run.sh": b"#!/bin/sh\nprintf ok\n",
            "expert-suites/demo-suite/CHANGELOG.md": b"# Log\n\n## [0.1.0] - 2026-01-01\n",
            "expert-suites/demo-suite/README.md": (
                "# Demo Suite\n\n"
                "> [下载完整专家套件](https://github.com/cat-xierluo/legal-skills/releases/latest/download/suite-demo-suite-0.1.0.zip)\n\n"
                "## 包含的 Skills\n\n| Skill | 在本套件中的作用 | 单独下载 |\n| :--- | :--- | :--- |\n"
                "| [alpha-skill](../../skills/alpha-skill/) | 示例成员 | [下载](https://github.com/cat-xierluo/legal-skills/releases/latest/download/alpha-skill-1.2.3.zip) |\n"
            ).encode("utf-8"),
        })
        link_path = "expert-suites/demo-suite/skills/alpha-skill"
        link_target = "../../../skills/alpha-skill"
        files[link_path] = link_target.encode()
        git_stream = b"commit refs/heads/main\ncommitter Fixture <fixture@example.invalid> 1700000000 +0000\ndata 9\nsynthetic\n"
        for name, content in files.items():
            file = repo / name
            file.parent.mkdir(parents=True, exist_ok=True)
            mode = "120000" if name == link_path else "100755" if name.endswith("/run.sh") else "100644"
            if mode == "120000":
                file.symlink_to(link_target)
            else:
                file.write_bytes(content)
                file.chmod(0o755 if mode == "100755" else 0o644)
            git_stream += f"M {mode} inline {name}\ndata {len(content)}\n".encode() + content + b"\n"
        git_stream += b"\ndone\n"
        run(["git", "fast-import", "--quiet"], cwd=repo, env=self.env, input_data=git_stream)
        # Populate only the isolated synthetic repository's index, never the task worktree.
        run(["git", "read-tree", "HEAD"], cwd=repo, env=self.env)
        current_python = self.root / "python-bin"
        current_python.mkdir()
        (current_python / "python3").symlink_to(sys.executable)
        for index, (timezone, mask) in enumerate((("UTC", 0o022), ("Pacific/Honolulu", 0o077))):
            os.utime(repo / "skills/alpha-skill/SKILL.md", (1000000000 + index * 10000,) * 2)
            env = {**self.env, "TZ": timezone, "OUTPUT_DIR": f"out{index}"}
            if index == 0:
                env["PATH"] = str(current_python) + os.pathsep + self.env["PATH"]
            if index:
                env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="tar.umask", GIT_CONFIG_VALUE_0="077")
            for script in ("build-zips.sh", "build-suite-zips.sh"):
                run(["bash", str(script_dir / script), "v2099.01.02"], cwd=repo, env=env, mask=mask)
        names = ("alpha-skill-1.2.3.zip", "suite-demo-suite-0.1.0.zip")
        for name in names:
            left, right = (repo / out / name for out in ("out0", "out1"))
            self.assertEqual(hashlib.sha256(left.read_bytes()).digest(), hashlib.sha256(right.read_bytes()).digest())
            run(["unzip", "-tq", str(left)], env=self.env)
            with zipfile.ZipFile(left) as archive:
                self.assertFalse(any(item.endswith("excluded.txt") for item in archive.namelist()))
                executable = next(i for i in archive.infolist() if i.filename.endswith("scripts/run.sh"))
                self.assertEqual((executable.external_attr >> 16) & 0o777, 0o755)
                self.assertEqual(archive.read(executable), b"#!/bin/sh\nprintf ok\n")
        for name, relative in ((names[0], "alpha-skill/scripts/run.sh"),
                               (names[1], "demo-suite/skills/alpha-skill/scripts/run.sh")):
            extracted = self.root / ("unpack-" + name)
            run(["unzip", "-q", str(repo / "out0" / name), "-d", str(extracted)], env=self.env)
            self.assertEqual((extracted / relative).read_bytes(), b"#!/bin/sh\nprintf ok\n")
            self.assertTrue((extracted / relative).stat().st_mode & stat.S_IXUSR)
        with zipfile.ZipFile(repo / "out0/suite-demo-suite-0.1.0.zip") as archive:
            self.assertIn("demo-suite/skills/alpha-skill/SKILL.md", archive.namelist())
            self.assertIn(b"/releases/download/v2099.01.02/", archive.read("demo-suite/README.md"))

        run(["bash", str(script_dir / "build-zips.sh"), "v2099.01.02"], cwd=repo,
            env={**self.env, "OUTPUT_DIR": "filtered", "SKIP_ARCHIVED": "alpha-skill"})
        self.assertFalse((repo / "filtered/alpha-skill-1.2.3.zip").exists())

        # Compare the first build with synthetic remote metadata from the second.
        names_file = self.root / "names.txt"
        names_file.write_text("\n".join(names) + "\n", encoding="utf-8")
        inventory = SCRIPTS / "asset_inventory.py"
        frozen = run([sys.executable, "-B", str(inventory), "snapshot", "--directory", str(repo / "out0"),
                      "--names-file", str(names_file)], env=self.env).stdout
        manifest = self.root / "manifest.json"
        manifest.write_bytes(frozen)
        remote = self.root / "remote.json"
        assets = [{"name": name, "size": (repo / "out1" / name).stat().st_size,
                   "digest": "sha256:" + hashlib.sha256((repo / "out1" / name).read_bytes()).hexdigest()}
                  for name in names]
        remote.write_text(json.dumps({"assets": assets}), encoding="utf-8")
        command = [sys.executable, "-B", str(inventory), "check", "--directory", str(repo / "out0"),
                   "--manifest", str(manifest), "--release-json", str(remote)]
        self.assertIn(b"VERIFIED", run(command, env=self.env).stdout)
        assets[0]["digest"] = None
        remote.write_text(json.dumps({"assets": assets}), encoding="utf-8")
        pending = subprocess.run(command, env=self.env, capture_output=True)
        self.assertEqual(pending.returncode, 2)
        self.assertIn(b"NOT_VERIFIED", pending.stdout)


if __name__ == "__main__":
    unittest.main()
