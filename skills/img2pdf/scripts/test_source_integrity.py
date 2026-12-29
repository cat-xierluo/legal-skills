"""合成输入验证切片来源和不可覆盖的输出合同。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import fitz
from PIL import Image
from pypdf import PdfWriter

import img_to_pdf


SCRIPT = Path(__file__).with_name("img_to_pdf.py")


class SourceIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="img2pdf-integrity-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def image(self, relative, color):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (100, 240), color).save(path)
        return path

    def cli(self, inputs, output, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "-i", *map(str, inputs),
                               "-o", str(output), *args], capture_output=True, text=True, timeout=30)

    def page_colors(self, path):
        colors = []
        with fitz.open(path) as doc:
            for page in doc:
                pix = page.get_pixmap(alpha=False)
                offset = (pix.height // 2 * pix.width + pix.width // 2) * pix.n
                colors.append(tuple(pix.samples[offset:offset + 3]))
        return colors

    def test_split_same_name_stem_and_repeated_inputs_keep_pages_and_mapping(self):
        red = self.image("red/same.png", "red")
        blue = self.image("blue/same.png", "blue")
        green = self.image("red/same.jpg", "green")
        out = self.root / "result.pdf"
        result = self.cli([red, blue, green, red], out, "--sort", "none", "--split",
                          "--split-height", "120", "--per-page", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        colors = self.page_colors(out)
        self.assertEqual(len(colors), 8)
        for index, expected in enumerate(["red", "red", "blue", "blue", "green", "green", "red", "red"]):
            r, g, b = colors[index]
            if expected == "red":
                self.assertTrue(r > 200 and g < 30 and b < 30, (index, colors[index]))
            elif expected == "blue":
                self.assertTrue(b > 200 and r < 30 and g < 30, (index, colors[index]))
            else:
                self.assertTrue(g > 90 and r < 30 and b < 30, (index, colors[index]))
        for index, path in enumerate([red, blue, green, red], 1):
            for part in range(2):
                page = (index - 1) * 2 + part + 1
                expected = f"来源 {index}: {path.resolve()} 像素行 [{part * 120}, {(part + 1) * 120}) → 第 {page} 页，第 1 格"
                self.assertIn(expected, result.stdout)

    def test_default_name_sort_is_stable_for_identical_names(self):
        blue = self.image("one/same.png", "blue")
        red = self.image("two/same.png", "red")
        out = self.root / "sorted.pdf"
        result = self.cli([blue, red], out, "--split", "--split-height", "120", "-n", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        colors = self.page_colors(out)
        self.assertTrue(all(c[2] > 200 for c in colors[:2]))
        self.assertTrue(all(c[0] > 200 for c in colors[2:]))

    def test_two_segments_per_page_report_and_render_order(self):
        red = self.image("a/long.png", "red")
        blue = self.image("b/long.png", "blue")
        out = self.root / "two-per-page.pdf"
        result = self.cli([red, blue], out, "--sort", "none", "--split", "--split-height", "120", "-n", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("像素行 [120, 240) → 第 1 页，第 2 格", result.stdout)
        self.assertIn("像素行 [0, 120) → 第 2 页，第 1 格", result.stdout)
        with fitz.open(out) as doc:
            self.assertEqual(len(doc), 2)
            for page, channel in zip(doc, (0, 2)):
                pix = page.get_pixmap(alpha=False)
                for x in (pix.width // 4, 3 * pix.width // 4):
                    offset = (pix.height // 2 * pix.width + x) * pix.n
                    self.assertGreater(pix.samples[offset + channel], 200)
                    self.assertLess(pix.samples[offset + (2 if channel == 0 else 0)], 30)

    def test_vertical_new_path_and_default_output_conflict(self):
        source = self.image("long.png", "blue")
        out = self.root / "vertical.pdf"
        skipped = self.root / "skipped.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        with skipped.open("wb") as f:
            writer.write(f)
        result = self.cli([skipped, source], out, "--mode", "vertical", "--sort", "none")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.page_colors(out)), 1)
        self.assertIn(f"来源 2: {source.resolve()} → 第 1 页，第 1 格", result.stdout)
        existing = self.root / "long_编排.pdf"
        existing.write_bytes(b"previous output")
        for extra in ([], ["--dry-run"]):
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), "-i", str(source), *extra],
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(existing.read_bytes(), b"previous output")

    def test_conflicts_preserve_pdf_and_all_aliases_in_both_modes(self):
        pdf = self.root / "source.pdf"
        writer = PdfWriter()
        for _ in range(4):
            writer.add_blank_page(width=100, height=100)
        with pdf.open("wb") as f:
            writer.write(f)
        before = pdf.read_bytes()
        image = self.image("source.png", "red")
        symlink = self.root / "alias.pdf"
        symlink.symlink_to(pdf)
        hardlink = self.root / "hard.pdf"
        os.link(pdf, hardlink)
        dangling = self.root / "dangling.pdf"
        dangling.symlink_to(self.root / "missing.pdf")
        existing = self.root / "existing.pdf"
        existing.write_bytes(b"existing bytes")
        for mode in ("nup", "vertical"):
            for target in (pdf, symlink, hardlink, dangling, existing):
                with self.subTest(mode=mode, target=target.name):
                    result = self.cli([pdf, image], target, "--mode", mode, "-n", "2")
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(pdf.read_bytes(), before)
                    self.assertEqual(existing.read_bytes(), b"existing bytes")
                    self.assertTrue(dangling.is_symlink())
                    self.assertFalse((self.root / "missing.pdf").exists())

    def test_normal_pdf_input_generates_new_output(self):
        pdf = self.root / "source.pdf"
        writer = PdfWriter()
        for _ in range(4):
            writer.add_blank_page(width=100, height=100)
        with pdf.open("wb") as f:
            writer.write(f)
        before = pdf.read_bytes()
        out = self.root / "new.pdf"
        result = self.cli([pdf], out, "-n", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        with fitz.open(out) as doc:
            self.assertEqual(len(doc), 2)
        self.assertEqual(pdf.read_bytes(), before)
        self.assertIn("原 PDF 第 4 页 → 第 2 页，第 2 格", result.stdout)

    def test_concurrent_destination_creation_is_not_overwritten(self):
        target = self.root / "occupied.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        link = os.link

        def competing_link(source, destination):
            Path(destination).write_bytes(b"other writer")
            return link(source, destination)

        with patch.object(img_to_pdf.os, "link", side_effect=competing_link):
            with self.assertRaises(FileExistsError):
                img_to_pdf.write_new_pdf(writer, target, 1)
        self.assertEqual(target.read_bytes(), b"other writer")
        self.assertEqual(list(self.root.glob(".img2pdf-*")), [])

    def test_writer_or_validation_failure_never_publishes_partial_output(self):
        target = self.root / "incomplete.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        with self.assertRaises(ValueError):
            img_to_pdf.write_new_pdf(writer, target, 2)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob(".img2pdf-*")), [])


if __name__ == "__main__":
    unittest.main()
