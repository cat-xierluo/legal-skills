#!/usr/bin/env python3
"""Regression tests for pdf-remove-watermark.py."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import fitz


SCRIPT_DIR = Path(__file__).parent


def load_module():
    spec = importlib.util.spec_from_file_location(
        "pdf_remove_watermark", SCRIPT_DIR / "pdf-remove-watermark.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load pdf-remove-watermark.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_pdf(path: Path, watermark: str | None = None, pages: int = 1) -> None:
    with fitz.open() as document:
        for index in range(pages):
            page = document.new_page()
            page.insert_text((72, 100), f"Body contract page {index + 1}")
            if watermark:
                page.insert_text((72, 200), watermark)
        document.save(path)


class RemoveWatermarkTest(unittest.TestCase):
    def test_copies_pages_when_no_watermark(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "in.pdf"
            output = Path(tmpdir) / "out.pdf"
            make_pdf(source, pages=2)

            stats = module.remove_watermarks(source, output)

            self.assertNotIn("status", stats)
            self.assertEqual(stats["total_pages"], 2)
            self.assertEqual(stats["pages_with_watermarks"], 0)
            with fitz.open(output) as document:
                self.assertEqual(len(document), 2)
                self.assertIn("Body contract page 1", document[0].get_text())

    def test_removes_confidential_keyword(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "in.pdf"
            output = Path(tmpdir) / "out.pdf"
            make_pdf(source, watermark="Confidential")

            stats = module.remove_watermarks(source, output)

            self.assertEqual(stats["pages_with_watermarks"], 1)
            self.assertEqual(stats["total_watermarks_removed"], 1)
            with fitz.open(output) as document:
                text = document[0].get_text()
                self.assertIn("Body contract page 1", text)
                self.assertNotIn("Confidential", text)

    def test_preserves_document_navigation_and_source(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "in.pdf"
            output = Path(tmpdir) / "out.pdf"
            with fitz.open() as document:
                document.new_page()
                document.new_page()
                document[0].insert_text((72, 100), "Synthetic introduction")
                document[1].insert_text((72, 100), "Synthetic appendix")
                document[1].insert_text((72, 200), "Confidential")
                document.set_toc([[1, "Appendix", 2]])
                document[0].insert_link({
                    "kind": fitz.LINK_GOTO, "from": fitz.Rect(72, 87, 185, 103),
                    "page": 1, "to": fitz.Point(72, 100),
                })
                document.save(source)
            original = source.read_bytes()

            stats = module.remove_watermarks(source, output)

            self.assertEqual(stats["total_watermarks_removed"], 1)
            self.assertEqual(source.read_bytes(), original)
            with fitz.open(output) as document:
                self.assertEqual(document.get_toc(), [[1, "Appendix", 2]])
                self.assertEqual(document[0].get_links()[0]["page"], 1)
                self.assertIn("Synthetic appendix", document[1].get_text())
                self.assertNotIn("Confidential", document[1].get_text())

    def test_rejects_output_alias_of_input(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "in.pdf"
            alias = Path(tmpdir) / "alias.pdf"
            make_pdf(source)
            alias.hardlink_to(source)
            original = source.read_bytes()
            for target in (source, alias):
                with self.subTest(target=target):
                    self.assertEqual(module.remove_watermarks(source, target)["status"], "error")
                    self.assertEqual(source.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
