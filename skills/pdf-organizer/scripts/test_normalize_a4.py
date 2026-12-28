"""A4 归一化的合成页面、内容坐标和注释回归，无需渲染。"""

import io
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject, RectangleObject

from pdf_organizer import normalize_a4_command, normalize_a4_pdf


class NormalizeA4Test(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "source.pdf"
        self.output = self.root / "result.pdf"

    def write_pages(self, angles, subtype="/Square"):
        writer = PdfWriter()
        for angle in angles:
            page = writer.add_blank_page(240, 360)
            page.mediabox = RectangleObject((10, 20, 250, 380))
            page.cropbox = RectangleObject((30, 40, 230, 340))
            page[NameObject("/Rotate")] = NumberObject(angle)
            markers = []
            for x, y in ((40, 310), (210, 310), (40, 60), (210, 60)):
                markers.append(f"{x} {y} 8 14 re S")
                writer.add_annotation(page, DictionaryObject({
                    NameObject("/Subtype"): NameObject(subtype),
                    NameObject("/Rect"): RectangleObject((x, y, x + 8, y + 14)),
                }))
            stream = DecodedStreamObject()
            stream.set_data(" ".join(markers).encode("ascii"))
            page[NameObject("/Contents")] = stream
        writer.write(self.source)

    def test_corner_markers_and_annotations_follow_displayed_crop(self):
        angles = (0, 90, 180, 270)
        self.write_pages(angles)
        original = self.source.read_bytes()
        result = normalize_a4_pdf(self.source, self.output)
        self.assertEqual(self.source.read_bytes(), original)
        pages = PdfReader(self.output).pages
        self.assertEqual(len(pages), len(angles))
        for index, angle in enumerate(angles):
            with self.subTest(rotation=angle):
                page = pages[index]
                width, height = (842, 595) if angle in (90, 270) else (595, 842)
                self.assertEqual(page.rotation, 0)
                self.assertEqual(tuple(page.mediabox), (0, 0, width, height))
                self.assertEqual(tuple(page.cropbox), (0, 0, width, height))
                self.assertEqual(result["pages"][index]["orientation"],
                                 "landscape" if width > height else "portrait")
                ops = page.get_contents().operations
                a, b, c, d, e, f = next(args for args, op in ops if op == b"cm")
                clip, *markers = [args for args, op in ops if op == b"re"]
                self.assertEqual(clip, [30, 40, 200, 300])
                self.assertEqual(len(markers), 4)
                self.assertEqual(len(page.annotations), 4)
                for marker, ref in zip(markers, page.annotations):
                    x, y, w, h = marker
                    # 以裁切框中心为原点，每次顺时针旋转四分之一圈。
                    dx, dy = x + w / 2 - 130, y + h / 2 - 190
                    for _ in range(angle // 90):
                        dx, dy = dy, -dx
                    scale = 842 / 300
                    cx, cy = width / 2 + dx * scale, height / 2 + dy * scale
                    self.assertAlmostEqual(a * (x + w / 2) + c * (y + h / 2) + e, cx, places=3)
                    self.assertAlmostEqual(b * (x + w / 2) + d * (y + h / 2) + f, cy, places=3)
                    if angle in (90, 270):
                        w, h = h, w
                    half_w, half_h = w * scale / 2, h * scale / 2
                    expected = (cx - half_w, cy - half_h, cx + half_w, cy + half_h)
                    for actual, wanted in zip(ref.get_object()["/Rect"], expected):
                        self.assertAlmostEqual(actual, wanted, places=3)

    def test_blank_page_in_place(self):
        writer = PdfWriter()
        writer.add_blank_page(400, 200).rotate(90)
        writer.write(self.source)
        normalize_a4_pdf(self.source)
        page, = PdfReader(self.source).pages
        self.assertEqual(tuple(page.mediabox), (0, 0, 595, 842))
        self.assertEqual(page.rotation, 0)

    def test_output_modes_existing_and_new(self):
        self.write_pages([0])
        self.source.chmod(0o644)
        normalize_a4_pdf(self.source)
        self.assertEqual(stat.S_IMODE(self.source.stat().st_mode), 0o644)
        self.output.write_bytes(b"old")
        self.output.chmod(0o640)
        normalize_a4_pdf(self.source, self.output)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o640)
        self.output.unlink()
        normalize_a4_pdf(self.source, self.output)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)

    def test_shifted_annotation_refuses_replacement_even_if_count_matches(self):
        self.write_pages([90])
        before = self.source.read_bytes()
        write = PdfWriter.write

        def shift(writer, stream):
            rect = writer.pages[0].annotations[0].get_object()["/Rect"]
            for index in (0, 2):
                rect[index] = NumberObject(int(rect[index]) + 2)
            return write(writer, stream)

        with patch.object(PdfWriter, "write", shift), redirect_stdout(io.StringIO()) as summary:
            code = normalize_a4_command([str(self.source)], True, None)
        self.assertEqual(code, 1)
        self.assertIn("注释位置不一致", summary.getvalue())
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_partial_write_cannot_replace_existing_output(self):
        self.write_pages([0, 90])
        before = self.source.read_bytes()
        self.output.write_text("旧件", encoding="utf-8")

        def fail(writer, stream):
            stream.write(b"partial")
            raise OSError("write failed")

        with patch.object(PdfWriter, "write", fail), self.assertRaisesRegex(OSError, "write failed"):
            normalize_a4_pdf(self.source, self.output)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "旧件")
        self.assertEqual(set(self.root.iterdir()), {self.source, self.output})

    def test_unsupported_geometry_leaves_both_files_unchanged(self):
        for angle, subtype in ((45, "/Square"), (270, "/Ink")):
            with self.subTest(angle=angle, subtype=subtype):
                self.write_pages([angle], subtype)
                before = self.source.read_bytes()
                self.output.write_text("旧件", encoding="utf-8")
                with self.assertRaises(ValueError):
                    normalize_a4_pdf(self.source, self.output)
                self.assertEqual(self.source.read_bytes(), before)
                self.assertEqual(self.output.read_text(encoding="utf-8"), "旧件")


if __name__ == "__main__":
    unittest.main()
