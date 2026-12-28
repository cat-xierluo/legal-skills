"""Synthetic checks for the standard-library, read-only preflight."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import archive_document as archive
import env_check

SCRIPT = Path(__file__).with_name("env_check.py")


class EnvCheckTests(unittest.TestCase):
    def assertSameInterpreter(self, parent, child):
        paths = f"父解释器={parent!r}，子解释器={child!r}"
        try:
            same = Path(parent).samefile(child)
        except (OSError, TypeError, ValueError) as exc:
            self.fail(f"无法核对解释器文件身份，{paths}，{exc}")
        self.assertTrue(same, f"解释器文件不同，{paths}")

    def test_interpreter_alias_matches(self):
        with tempfile.TemporaryDirectory() as temp:
            alias = Path(temp) / "别名"
            alias.symlink_to(sys.executable)
            self.assertSameInterpreter(sys.executable, str(alias))

    def test_same_version_different_files_do_not_match(self):
        with tempfile.TemporaryDirectory() as temp:
            parent, child = Path(temp) / "parent", Path(temp) / "child"
            for path in (parent, child):
                path.write_text("Python 3.10", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "解释器文件不同") as error:
                self.assertSameInterpreter(str(parent), str(child))
            for path in (parent, child):
                self.assertIn(str(path), str(error.exception))

    def test_missing_interpreter_is_inconclusive(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(AssertionError, "无法核对解释器文件身份"):
                self.assertSameInterpreter(sys.executable, str(Path(temp) / "missing"))

    def test_ignores_private_config_and_does_not_create_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "config"
            config.mkdir()
            private_config = config / "lawyers.json"
            private_config.write_text("invalid synthetic private config", encoding="utf-8")
            with mock.patch.object(archive, "CONFIG_DIR", config), \
                    mock.patch.object(env_check, "ARCHIVE_DIR", root / "archive"):
                result = env_check.run(cwd=root)
            self.assertTrue(result["ready"])
            self.assertNotIn("lawyers", json.dumps(result))
            self.assertFalse((root / "archive").exists())

    def test_resolves_same_case_base_as_archiver_with_conflicting_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            case_dir = root / "260101 合成案卷"
            case_dir.mkdir()
            checks = env_check.run(root=root / "missing", cwd=case_dir)["checks"]
            selected = next(check for check in checks if check["name"] == "archive")
            self.assertEqual(selected["basis"], "cwd_is_case_dir")
            self.assertEqual(selected["base"], str(case_dir.resolve()))

    def test_invalid_workspace_configuration_does_not_block_download(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "workspace.json").write_text("[]", encoding="utf-8")
            with mock.patch.object(archive, "CONFIG_DIR", root):
                result = env_check.run(cwd=root)
                self.assertTrue(result["ready"])
                selected = next(check for check in result["checks"] if check["name"] == "archive")
                self.assertEqual(selected["status"], "warn")
                with self.assertRaises(ValueError):
                    archive.resolve_base(None, root)

    def test_cli_runs_without_site_packages_and_reports_missing_archive_root(self):
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.run(
                [sys.executable, "-S", str(SCRIPT), "--root", str(Path(temp) / "missing")],
                cwd=temp, capture_output=True, text=True, check=True,
            )
        data = json.loads(result.stdout)
        self.assertTrue(data["ready"])
        self.assertSameInterpreter(sys.executable, data.get("python_executable"))
        self.assertEqual({check["name"] for check in data["checks"]},
                         {"python", "pdftotext", "archive", "skill_dir"})
        self.assertIn("warn", {check["status"] for check in data["checks"]})


if __name__ == "__main__":
    unittest.main()
