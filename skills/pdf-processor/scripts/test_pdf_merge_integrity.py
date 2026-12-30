"""Synthetic CLI and write-failure regressions for complete PDF merges."""
import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz

SCRIPT = Path(__file__).with_name("pdf-merge.py")


def make_pdf(path, page_texts):
    with fitz.open() as doc:
        for text in page_texts:
            page = doc.new_page(width=200, height=300)
            page.insert_text((25, 45), text)
        doc.save(path)
    return path


def texts(path):
    with fitz.open(path) as doc:
        return [page.get_text().strip() for page in doc]


class MergeIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.first = make_pdf(self.root / "first.pdf", ["first page"])
        self.second = make_pdf(self.root / "second.pdf", ["second page", "third page"])
        self.out = self.root / "merged.pdf"

    def cli(self, inputs, output=None, *args):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "-i", *map(str, inputs),
             "-o", str(output or self.out), *args],
            capture_output=True, text=True, timeout=30,
        )

    def module(self):
        spec = importlib.util.spec_from_file_location("pdf_merge_integrity", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_invalid_requested_inputs_forbid_partial_success(self):
        not_pdf = self.root / "not-pdf.txt"
        not_pdf.write_bytes(b"not a PDF")
        for invalid in (self.root / "missing.pdf", not_pdf):
            with self.subTest(invalid=invalid.name):
                result = self.cli([self.first, invalid, self.second])
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(self.out.exists())
                self.assertNotIn("合并完成", result.stdout)

    def test_corrupt_and_encrypted_inputs_leave_existing_output_untouched(self):
        corrupt = self.root / "corrupt.pdf"
        corrupt.write_bytes(b"not a pdf")
        encrypted = self.root / "encrypted.pdf"
        with fitz.open(self.first) as doc:
            doc.save(encrypted, encryption=fitz.PDF_ENCRYPT_AES_256,
                     user_pw="synthetic", owner_pw="synthetic-owner")
        self.out.write_bytes(b"previous output")
        for bad in (corrupt, encrypted):
            with self.subTest(input=bad.name):
                result = self.cli([self.first, bad])
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.out.read_bytes(), b"previous output")
                self.assertFalse((self.root / "merged_1.pdf").exists())

    def test_existing_destination_and_input_are_not_overwritten(self):
        self.out.write_bytes(b"older synthetic output")
        for output, expected in ((self.out, self.root / "merged_1.pdf"),
                                 (self.first, self.root / "first_1.pdf")):
            with self.subTest(output=output.name):
                before = output.read_bytes()
                result = self.cli([self.first, self.second], output)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output.read_bytes(), before)
                self.assertIn(str(expected), result.stdout)
                self.assertEqual(texts(expected), ["first page", "second page", "third page"])

    def test_broken_output_link_is_not_followed(self):
        outside = self.root / "outside.pdf"
        self.out.symlink_to(outside)
        result = self.cli([self.first, self.second])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.out.is_symlink())
        self.assertFalse(outside.exists())
        self.assertEqual(texts(self.root / "merged_1.pdf"), ["first page", "second page", "third page"])

    def test_write_failure_preserves_requested_destination(self):
        module = self.module()
        self.out.write_bytes(b"older synthetic output")
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}

        def failed_write(_self, stream):
            stream.write(b"partial pdf")
            raise OSError("synthetic write failure")

        with patch.object(module.PdfWriter, "write", failed_write), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(OSError):
                module.merge_pdfs_with_numbering([str(self.first), str(self.second)], str(self.out), add_numbers=False)
        after = {p.name: p.read_bytes() for p in self.root.iterdir()}
        self.assertEqual(after, before)

    def test_short_serialized_document_is_not_published(self):
        module = self.module()

        def short_write(_self, stream):
            with fitz.open() as doc:
                doc.new_page(width=200, height=300)
                stream.write(doc.tobytes())

        with patch.object(module.PdfWriter, "write", short_write), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                module.merge_pdfs_with_numbering([str(self.first), str(self.second)], str(self.out), add_numbers=False)
        self.assertFalse(self.out.exists())

    def test_numbering_cannot_drop_a_requested_attachment_page(self):
        module = self.module()

        def short_numbering(_source, target, **_kwargs):
            make_pdf(target, ["only one numbered page"])

        with patch.object(module, "add_page_numbers_external", short_numbering), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                module.merge_pdfs_with_numbering([str(self.first), str(self.second)], str(self.out), add_numbers=True)
        self.assertFalse(self.out.exists())

    def test_concurrent_destination_creation_uses_next_name(self):
        module = self.module()
        original_write = module.PdfWriter.write

        def concurrent_write(writer, stream):
            self.out.write_bytes(b"other writer")
            return original_write(writer, stream)

        with patch.object(module.PdfWriter, "write", concurrent_write), contextlib.redirect_stdout(io.StringIO()):
            actual = module.merge_pdfs_with_numbering([str(self.first), str(self.second)], str(self.out), add_numbers=False)
        self.assertEqual(self.out.read_bytes(), b"other writer")
        self.assertEqual(actual, self.root / "merged_1.pdf")
        self.assertEqual(texts(actual), ["first page", "second page", "third page"])

    def test_numbering_keeps_original_pages_and_order(self):
        before = (self.first.read_bytes(), self.second.read_bytes())
        result = self.cli([self.first, self.second], self.out, "--add-numbers", "--continuous")
        self.assertEqual(result.returncode, 0, result.stderr)
        merged = texts(self.out)
        self.assertEqual(len(merged), 3)
        for i, expected in enumerate(["first page", "second page", "third page"], 1):
            self.assertIn(expected, merged[i-1])
            self.assertIn(str(i), merged[i-1].splitlines())
        self.assertEqual((self.first.read_bytes(), self.second.read_bytes()), before)


if __name__ == "__main__":
    unittest.main()
