#!/usr/bin/env python3
"""Regression tests for range-based PDF splitting."""

import tempfile
import importlib.util
import unittest
from pathlib import Path

import fitz


SCRIPT_DIR = Path(__file__).parent


def load_module(module_name: str, filename: str):
    spec = importlib.util.spec_from_file_location(module_name, SCRIPT_DIR / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pdf_split = load_module("pdf_split_entry", "pdf-split.py")
parse_ranges = pdf_split.parse_ranges
split_pdf = pdf_split.split_pdf
unique_output_path = pdf_split.unique_output_path


def make_pdf(path: Path, page_count: int) -> Path:
    with fitz.open() as document:
        for index in range(page_count):
            page = document.new_page(width=595, height=842)
            page.insert_text((72, 100), f"page {index + 1}", fontsize=12)
        document.save(path)
    return path


class ParseRangesTest(unittest.TestCase):
    def test_accepts_full_coverage(self):
        self.assertEqual(parse_ranges("1-1,2-4,5-7", 7), [(1, 1), (2, 4), (5, 7)])
        self.assertEqual(parse_ranges("1-3", 3), [(1, 3)])

    def test_rejects_incomplete_coverage(self):
        with self.assertRaises(ValueError):
            parse_ranges("1-2", 3)

    def test_rejects_overlap(self):
        with self.assertRaises(ValueError):
            parse_ranges("1-2,2-3", 3)

    def test_rejects_out_of_range_pages(self):
        with self.assertRaises(ValueError):
            parse_ranges("0-3", 3)
        with self.assertRaises(ValueError):
            parse_ranges("1-4", 3)

    def test_rejects_empty_and_malformed_input(self):
        with self.assertRaises(ValueError):
            parse_ranges("", 3)
        with self.assertRaises(ValueError):
            parse_ranges("1-a", 3)


class SplitPdfTest(unittest.TestCase):
    def test_writes_one_file_per_range(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "scan.pdf", 3)
            output_dir = Path(tmpdir) / "out"

            written = split_pdf(source, output_dir, "1-1,2-3")

            self.assertEqual([path.name for path in written], ["scan_p1-1.pdf", "scan_p2-3.pdf"])
            self.assertEqual(
                [len(fitz.open(path)) for path in written],
                [1, 2],
            )
            with fitz.open(written[1]) as part:
                self.assertIn("page 2", part[0].get_text())
                self.assertIn("page 3", part[1].get_text())

    def test_names_must_match_range_count(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = make_pdf(Path(tmpdir) / "scan.pdf", 3)

            with self.assertRaises(ValueError):
                split_pdf(source, Path(tmpdir) / "out", "1-1,2-3", ["only-one"])

    def test_existing_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            source = make_pdf(output_dir / "scan.pdf", 1)
            existing = output_dir / "scan_p1-1.pdf"
            existing.write_bytes(b"keep me")

            written = split_pdf(source, output_dir, "1-1")

            self.assertEqual(written[0].name, "scan_p1-1_1.pdf")
            self.assertEqual(existing.read_bytes(), b"keep me")
            self.assertEqual(
                unique_output_path(output_dir, "scan_p1-1").name,
                "scan_p1-1_2.pdf",
            )


if __name__ == "__main__":
    unittest.main()
