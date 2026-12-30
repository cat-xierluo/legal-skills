"""Offline CLI regression for preserving existing application source and outputs."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("script.py")
TEMPLATE = SCRIPT.parent.parent / "templates" / "导入商品信息.xlsx"
HAS_OPENPYXL = importlib.util.find_spec("openpyxl") is not None
ITEMS = [{"类别": 9, "类似群": "0901", "商品名称": "合成商品"}]


@unittest.skipUnless(HAS_OPENPYXL, "需要已有 openpyxl；不自动安装")
class OutputSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def run_cli(self, out, *args, items=ITEMS, script=SCRIPT):
        return subprocess.run(
            [sys.executable, "-B", str(script), "--output", str(out), *args],
            input=json.dumps(items, ensure_ascii=True), capture_output=True, text=True, timeout=20,
        )

    def test_force_cannot_overwrite_source_or_hardlink_alias(self):
        source = self.root / "input.xlsx"
        before = json.dumps(ITEMS, ensure_ascii=False).encode()
        source.write_bytes(before)
        alias = self.root / "alias.xlsx"
        os.link(source, alias)
        for output in (source, alias):
            with self.subTest(output=output.name):
                source.write_bytes(before)
                result = self.run_cli(output, "--input", str(source), "--force")
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertEqual(source.read_bytes(), before)
                self.assertEqual(alias.read_bytes(), before)
                self.assertNotIn("[完成]", result.stderr)

    def test_force_cannot_replace_bundled_template(self):
        # Use a private, disposable copy of the public template and script.
        skill = self.root / "skill"
        (skill / "scripts").mkdir(parents=True)
        (skill / "templates").mkdir()
        script_copy = skill / "scripts" / SCRIPT.name
        template_copy = skill / "templates" / TEMPLATE.name
        shutil.copyfile(SCRIPT, script_copy)
        shutil.copyfile(TEMPLATE, template_copy)
        before = template_copy.read_bytes()
        result = self.run_cli(template_copy, "--force", script=script_copy)
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertEqual(template_copy.read_bytes(), before)

    def test_force_refuses_output_symlink_without_touching_target(self):
        outside = self.root / "outside.xlsx"
        outside.write_bytes(b"existing synthetic output")
        dest = self.root / "chosen"
        dest.mkdir()
        out = dest / "link.xlsx"
        out.symlink_to(outside)
        result = self.run_cli(out, "--force")
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertTrue(out.is_symlink())
        self.assertEqual(outside.read_bytes(), b"existing synthetic output")

    def test_invalid_xml_text_preserves_previous_workbook(self):
        out = self.root / "goods.xlsx"
        original = self.run_cli(out)
        self.assertEqual(original.returncode, 0, original.stderr)
        before = out.read_bytes()
        for bad in ("bad\uD800", "bad\uFFFE", "bad\x00"):
            with self.subTest(bad=repr(bad)):
                out.write_bytes(before)
                result = self.run_cli(out, "--force", items=[dict(ITEMS[0], 商品名称=bad)])
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertEqual(out.read_bytes(), before)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("[完成]", result.stderr)

    def test_atomic_save_preserves_existing_and_leaves_no_partial_on_error(self):
        from openpyxl.workbook.workbook import Workbook

        spec = importlib.util.spec_from_file_location("trademark_output_safety", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        def failed_save(_self, path):
            Path(path).write_bytes(b"partial")
            raise OSError("synthetic save failure")

        for existing in (True, False):
            with self.subTest(existing=existing):
                out = self.root / "goods.xlsx"
                if existing:
                    out.write_bytes(b"old")
                else:
                    out.unlink(missing_ok=True)
                argv = [str(SCRIPT), "--output", str(out)] + (["--force"] if existing else [])
                with patch.object(Workbook, "save", failed_save), patch("sys.argv", argv), \
                     patch("sys.stdin", io.StringIO(json.dumps(ITEMS))), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises((SystemExit, OSError)):
                        module.main()
                if existing:
                    self.assertEqual(out.read_bytes(), b"old")
                else:
                    self.assertFalse(out.exists())
                self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["goods.xlsx"] if existing else [])

    def test_no_force_does_not_overwrite_concurrently_created_file(self):
        from openpyxl.workbook.workbook import Workbook
        spec = importlib.util.spec_from_file_location("trademark_output_race", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        out = self.root / "goods.xlsx"
        original_save = Workbook.save

        def concurrent_save(workbook, path):
            out.write_bytes(b"other writer")
            original_save(workbook, path)

        with patch.object(Workbook, "save", concurrent_save), \
             patch("sys.argv", [str(SCRIPT), "--output", str(out)]), \
             patch("sys.stdin", io.StringIO(json.dumps(ITEMS))), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                module.main()
            self.assertNotEqual(error.exception.code, 0)
        self.assertEqual(out.read_bytes(), b"other writer")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["goods.xlsx"])

    def test_valid_force_replaces_workbook(self):
        from openpyxl import load_workbook
        out = self.root / "goods.xlsx"
        self.assertEqual(self.run_cli(out).returncode, 0)
        result = self.run_cli(out, "--force", items=[dict(ITEMS[0], 商品名称="另一合成商品")])
        self.assertEqual(result.returncode, 0, result.stderr)
        workbook = load_workbook(out)
        try:
            self.assertEqual(workbook.active["D2"].value, "另一合成商品")
        finally:
            workbook.close()

    def test_output_requires_xlsx_suffix(self):
        out = self.root / "goods.txt"
        result = self.run_cli(out)
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
