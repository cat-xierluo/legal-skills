"""A failed conversion must not report successful process status."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docx import Document

import md2word

SCRIPT = Path(__file__).with_name("md2word.py")


class CliStatusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.source = self.directory / "合成条件.md"
        self.source.write_text("合成费用：100元。\n", encoding="utf-8")
        self.output = self.directory / "out.docx"

    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                              capture_output=True, text=True, env=env)

    def assert_failure(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.output.exists())
        self.assertNotIn("✅ Word文档已生成", result.stdout)

    def test_yaml_runtime_load_failure_is_nonzero(self):
        mock_dir = self.directory / "mock_dependency"
        mock_dir.mkdir()
        (mock_dir / "yaml.py").write_text(
            "def safe_load(_):\n"
            "    raise AttributeError(\"module 'collections' has no attribute 'Hashable'\")\n",
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["PYTHONPATH"] = str(mock_dir) + os.pathsep + env.get("PYTHONPATH", "")
        result = self.cli(self.source, self.output, "--preset=legal", env=env)
        self.assert_failure(result)
        self.assertIn("Hashable", result.stdout + result.stderr)

    def test_missing_or_malformed_config_and_preset(self):
        config = self.directory / "malformed.yaml"
        config.write_text("page: [", encoding="utf-8")
        for args in [
            ["--preset=synthetic-no-such-preset"],
            ["--config", config],
            ["--config", self.directory / "absent.yaml"],
        ]:
            with self.subTest(args=args):
                self.assert_failure(self.cli(self.source, self.output, *args))

    def test_missing_source_and_conversion_io_error(self):
        self.assert_failure(self.cli(self.directory / "absent.md", self.output))
        existing_file = self.directory / "not-a-directory"
        existing_file.write_bytes(b"existing")
        result = self.cli(self.source, existing_file / "out.docx")
        self.assert_failure(result)
        self.assertEqual(existing_file.read_bytes(), b"existing")

    def test_missing_all_book_chapters_is_nonzero(self):
        self.assert_failure(self.cli("--book", self.directory / "absent.md", "-o", self.output))

    def test_explicit_missing_chapters_leave_output_untouched(self):
        missing = self.directory / "missing.md"
        another_missing = self.directory / "missing-two.md"
        for existing in (False, True):
            with self.subTest(existing=existing):
                if existing:
                    self.output.write_bytes(b"prior output")
                result = self.cli("--book", self.source, missing, another_missing,
                                  "-o", self.output, "--preset=book-publish")
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(missing.name, result.stdout + result.stderr)
                self.assertIn(another_missing.name, result.stdout + result.stderr)
                self.assertNotIn("✅ Word文档已生成", result.stdout)
                if existing:
                    self.assertEqual(self.output.read_bytes(), b"prior output")
                else:
                    self.assertFalse(self.output.exists())
                self.assertFalse(Path(str(self.output) + ".merged.md").exists())

    def test_unreadable_chapter_is_reported_before_output(self):
        denied = self.directory / "unreadable.md"
        other = self.directory / "other-missing.md"
        denied.write_text("合成材料", encoding="utf-8")
        cfg = md2word.get_preset("book-publish")
        real_open = open

        def simulated_open(path, *args, **kwargs):
            if str(path) == str(denied):
                raise PermissionError("synthetic read denial")
            return real_open(path, *args, **kwargs)

        from contextlib import redirect_stdout
        from io import StringIO
        log = StringIO()
        with patch.object(md2word, "open", side_effect=simulated_open, create=True), redirect_stdout(log):
            success = md2word.create_book([str(self.source), str(denied), str(other)],
                                          str(self.output), cfg)
        self.assertFalse(success)
        self.assertIn(denied.name, log.getvalue())
        self.assertIn(other.name, log.getvalue())
        self.assertFalse(self.output.exists())
        self.assertFalse(Path(str(self.output) + ".merged.md").exists())

    def test_book_explicit_selection_and_full_order(self):
        chapters = [self.directory / f"chapter-{i}.md" for i in (1, 2, 3)]
        for i, path in enumerate(chapters, 1):
            path.write_text(f"# 合成章{i}\n\n章节事实{i}。\n", encoding="utf-8")
        for indices in ([0, 1, 2], [0, 2]):
            with self.subTest(indices=indices):
                result = self.cli("--book", *[chapters[i] for i in indices],
                                  "-o", self.output, "--preset=book-publish")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                doc = Document(self.output)
                self.assertEqual(len(doc.sections), len(indices))
                headings = [p.text for p in doc.paragraphs if p.text.startswith("合成章")]
                self.assertEqual(headings, [f"合成章{i + 1}" for i in indices])
                self.assertFalse(Path(str(self.output) + ".merged.md").exists())
                self.output.unlink()

    def test_existing_valid_book_and_single_conversion_exit_zero(self):
        for args in [(self.source, self.output), ("--book", self.source, "-o", self.output)]:
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(self.output.is_file())
                self.assertIn("合成费用：100元。", [p.text for p in Document(self.output).paragraphs])
                self.output.unlink()

    def test_list_presets_is_still_successful(self):
        result = self.cli("--list-presets")
        self.assertEqual(result.returncode, 0)
        self.assertIn("legal", result.stdout)

    def test_auto_mode_error_status(self):
        cfg = md2word.get_preset("legal")
        for selected, effects in [([], []), ([str(self.source)], [OSError("synthetic I/O")]),
                                  ([str(self.source), "another.md"], [None, OSError("synthetic I/O")])]:
            with self.subTest(selected=selected), \
                    patch.object(md2word, "find_md_files", return_value=selected), \
                    patch.object(md2word, "create_word_document", side_effect=effects):
                self.assertEqual(md2word.auto_mode(cfg), 1)

    def test_auto_mode_all_success_is_zero(self):
        cfg = md2word.get_preset("legal")
        with patch.object(md2word, "find_md_files", return_value=[str(self.source)]), \
                patch.object(md2word, "create_word_document"):
            self.assertEqual(md2word.auto_mode(cfg), 0)


if __name__ == "__main__":
    unittest.main()
