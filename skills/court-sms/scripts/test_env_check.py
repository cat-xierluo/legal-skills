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
        self.assertEqual(data["python_executable"], sys.executable)
        self.assertEqual({check["name"] for check in data["checks"]},
                         {"python", "pdftotext", "archive", "skill_dir"})
        self.assertIn("warn", {check["status"] for check in data["checks"]})


if __name__ == "__main__":
    unittest.main()
