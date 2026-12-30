"""Synthetic PDF page identity and boundaries, with no OCR service calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
import contextlib
import io
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = Image = None

import convert
import rapid_ocr
import router
from base import ConvertOptions
from common import build_source_info
from pdf_tools import format_pages_compact, split_pdf_by_batch_size
from linebreaks import run_linebreak_postprocess

LABELS = ("第一页材料条款", "第二页材料条款", "第三页材料条款")


class ColorOCR:
    """Deterministic OCR substitute reads the real rendered PDF center color."""
    def __call__(self, image):
        # RapidOCR sees BGR: dominant red, green, blue identify original pages.
        page = 2 - int(image[image.shape[0] // 2, image.shape[1] // 2].argmax())
        return [[[[5, 5], [30, 5], [30, 15], [5, 15]], LABELS[page], 1.0]]


@unittest.skipUnless(np is not None and Image is not None, "本地 RapidOCR 渲染测试需要 numpy/Pillow")
class RapidPageSelectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.pdf = self.folder / "synthetic.pdf"
        images = [Image.new("RGB", (100, 100), color) for color in ("red", "lime", "blue")]
        images[0].save(self.pdf, save_all=True, append_images=images[1:])
        for image in images:
            image.close()

    def backend(self, pages):
        with patch.object(rapid_ocr, "_load_rapid_class", return_value=ColorOCR):
            return rapid_ocr.RapidOCRBackend({}).convert(
                build_source_info(str(self.pdf)), ConvertOptions(pages=pages), self.folder, self.folder
            )

    def test_explicit_single_page_uses_correct_pixels_and_original_page_label(self):
        for number in (1, 2, 3):
            with self.subTest(page=number):
                result = self.backend(str(number))
                self.assertEqual(result.markdown.strip(), LABELS[number - 1])
                self.assertEqual([p["page"] for p in result.metadata["pages"]], [number])

    def test_range_and_reordered_pages_keep_original_identity_and_requested_order(self):
        for spec, expected in [("1-3", [1, 2, 3]), ("3,1,3,2", [3, 1, 2]), ("2-3", [2, 3])]:
            with self.subTest(spec=spec):
                result = self.backend(spec)
                self.assertEqual([p["page"] for p in result.metadata["pages"]], expected)
                self.assertEqual(result.markdown, "\n\n".join(LABELS[n - 1] for n in expected) + "\n")

    def test_all_pages_preserve_page_boundaries_against_line_merge(self):
        result = self.backend(None)
        self.assertEqual([p["page"] for p in result.metadata["pages"]], [1, 2, 3])
        self.assertEqual(result.markdown, "\n\n".join(LABELS) + "\n")
        self.assertEqual(run_linebreak_postprocess(result.markdown).text, "\n\n".join(LABELS))

    def test_actual_cli_explicit_local_route_outputs_selected_page(self):
        target = self.folder / "selected.md"
        with patch.object(convert, "load_env", return_value={}), \
                patch.object(router, "resolve_mineru_token", return_value=""), \
                patch.object(rapid_ocr, "_load_rapid_class", return_value=ColorOCR), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            status = convert.main([str(self.pdf), "--backend", "rapid", "--text-layer", "never",
                                   "--pages", "2", "--no-post-process", "--no-archive",
                                   "--output", str(target)])
        self.assertEqual(status, 0)
        self.assertEqual(target.read_text(encoding="utf-8"), LABELS[1])

    def test_pdf_batch_label_preserves_actual_selected_order(self):
        self.assertEqual(format_pages_compact([2, 0, 1]), "3,1-2")
        batches = split_pdf_by_batch_size(input_path=self.pdf, output_dir=self.folder / "batches",
                                          batch_size=3, page_indices=[2, 0, 1])
        self.assertEqual([batch["label"] for batch in batches], ["3,1-2"])
        with patch.object(rapid_ocr, "_load_rapid_class", return_value=ColorOCR):
            subset = rapid_ocr.RapidOCRBackend({}).convert(
                build_source_info(str(batches[0]["path"])), ConvertOptions(), self.folder, self.folder
            )
        self.assertEqual(subset.markdown.split(), [LABELS[2], LABELS[0], LABELS[1]])


if __name__ == "__main__":
    unittest.main()
