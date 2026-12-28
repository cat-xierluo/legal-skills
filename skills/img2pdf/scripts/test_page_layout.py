"""用合成尺寸检查 A4 格位，不打开图片或写出 PDF。"""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from img_to_pdf import A4_LANDSCAPE, A4_PORTRAIT, build_pdf, compute_grid


class PageLayoutTest(unittest.TestCase):
    def check_layout(self, per_page, orientation, size, count):
        width, height = size
        margin = 20
        cols, rows = (2, 2) if per_page == 4 else (per_page, 1)
        cell_w = (width - (cols + 1) * margin) / cols
        cell_h = (height - (rows + 1) * margin) / rows
        items = [(i, w, h) for i, (w, h) in enumerate(
            [(100, 200), (400, 50), (80, 80), (90, 150), (30, 60), (60, 30), (50, 70)][:count]
        )]
        pages = [Mock() for _ in range((count + per_page - 1) // per_page)]
        with patch("pypdf.PdfWriter") as writer, redirect_stdout(io.StringIO()):
            writer.return_value.add_blank_page.side_effect = pages
            result = build_pdf(items, Path("unused.pdf"), per_page, margin, orientation, dry_run=True)
        self.assertEqual(result["output_pages"], len(pages))
        writer.return_value.add_blank_page.assert_called_with(width=width, height=height)
        for page_no, page in enumerate(pages):
            chunk = items[page_no * per_page:(page_no + 1) * per_page]
            calls = page.merge_transformed_page.call_args_list
            self.assertEqual(len(calls), len(chunk))
            for pos, (call, (item, w, h)) in enumerate(zip(calls, chunk)):
                self.assertEqual(call.args[0], item)
                sx, b, c, sy, x, y = call.args[1].ctm
                self.assertEqual((b, c), (0, 0))
                self.assertEqual(sx, sy)
                self.assertAlmostEqual(sx, min(cell_w / w, cell_h / h))
                row, col = divmod(pos, cols)
                left = margin + col * (cell_w + margin)
                top = height - margin - row * (cell_h + margin)
                self.assertAlmostEqual(x + w * sx / 2, left + cell_w / 2)
                self.assertAlmostEqual(y + h * sy / 2, top - cell_h / 2)

    def test_four_per_page_fills_rows_from_top_left(self):
        for mode, size in (("auto", A4_LANDSCAPE), ("landscape", A4_LANDSCAPE), ("portrait", A4_PORTRAIT)):
            for count in (4, 5, 6, 7):
                with self.subTest(mode=mode, count=count):
                    self.check_layout(4, mode, size, count)

    def test_margin_cannot_consume_all_cell_space(self):
        with self.assertRaises(ValueError):
            compute_grid(4, A4_PORTRAIT, 200)

    def test_one_to_three_per_page_keep_one_row(self):
        for n in (1, 2, 3):
            with self.subTest(n=n):
                self.check_layout(n, "landscape", A4_LANDSCAPE, n)


if __name__ == "__main__":
    unittest.main()
