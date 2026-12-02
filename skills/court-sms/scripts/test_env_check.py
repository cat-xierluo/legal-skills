"""Synthetic tests for env_check.py. No court service or case data is accessed."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import env_check

SCRIPT = Path(__file__).with_name("env_check.py")


class VersionParsingTests(unittest.TestCase):
    def test_version_tuple(self):
        self.assertEqual(env_check._ver_tuple("6.0.2"), (6, 0, 2))
        self.assertEqual(env_check._ver_tuple("4.2b4"), (4, 2))
        self.assertEqual(env_check._ver_tuple(""), None)


class YamlCheckTests(unittest.TestCase):
    def test_old_yaml_fails_with_fix(self):
        c = env_check.check_yaml("4.2").to_dict()
        self.assertEqual(c["status"], "fail")
        self.assertIn("PyYAML>=6.0.2", c["fix"])

    def test_between_version_fails(self):
        self.assertEqual(env_check.check_yaml("5.4.1").to_dict()["status"], "fail")

    def test_new_yaml_ok(self):
        c = env_check.check_yaml("6.0.2").to_dict()
        self.assertEqual(c["status"], "ok")
        self.assertIsNone(c["fix"])

    def test_unparseable_version_warns(self):
        self.assertEqual(env_check.check_yaml("unknown").to_dict()["status"], "warn")

    def test_import_error_reports_fail(self):
        with mock.patch.dict(sys.modules, {"yaml": None}):
            c = env_check.check_yaml().to_dict()
        self.assertEqual(c["status"], "fail")


class ArchiveBaseTests(unittest.TestCase):
    def test_cwd_is_case_dir_wins_over_config(self):
        with tempfile.TemporaryDirectory() as d:
            case = Path(d) / "260101 甲 乙 合同纠纷"
            case.mkdir()
            (case / "case.yaml").write_text("meta: {}\n", encoding="utf-8")
            c = env_check.check_archive_root(None, case).to_dict()
            self.assertEqual(c["basis"], "cwd_is_case_dir")
            self.assertEqual(c["status"], "ok")

    def test_explicit_root_missing_fails(self):
        c = env_check.check_archive_root(Path("/nonexistent/__env_check__"), Path.cwd()).to_dict()
        self.assertEqual(c["status"], "fail")
        self.assertTrue(c["fix"])

    def test_case_dir_detection_by_name(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(env_check.looks_like_case_dir(Path(d) / "260101 x"))
            self.assertFalse(env_check.looks_like_case_dir(Path(d) / "docs"))


class CliTests(unittest.TestCase):
    def test_quiet_exit_codes(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--quiet", "--yaml-version", "4.2"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        r = subprocess.run([sys.executable, str(SCRIPT), "--quiet", "--yaml-version", "6.0.2"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_json_output_shape(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--yaml-version", "6.0.2"],
                           capture_output=True, text=True)
        d = json.loads(r.stdout)
        self.assertIn("checks", d)
        self.assertIn("fixes", d)
        names = {c["name"] for c in d["checks"]}
        self.assertTrue({"python", "yaml", "pdftotext", "archive", "skill_dir"} <= names)

    def test_lawyers_privacy_not_leaked(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(env_check, "CONFIG_DIR", Path(d)), \
                mock.patch.object(env_check, "SKILL_DIR", Path(d)):
            (Path(d) / "lawyers.json").write_text(
                '{"lawyers":{"a":{"name":"x","mobile":"13800001234"}}}', encoding="utf-8")
            os.chmod(Path(d) / "lawyers.json", 0o600)
            r = subprocess.run([sys.executable, str(SCRIPT), "--yaml-version", "6.0.2"],
                               capture_output=True, text=True)
            self.assertNotIn("13800001234", r.stdout)
            self.assertNotIn("1234", r.stdout)


if __name__ == "__main__":
    unittest.main()
