"""只检查层报告。合成 PDF 仅含文本页和空白页，不渲染页面。"""

import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import fitz

import pdf_runtime


class LayerProfileTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.source = Path(workspace.name) / "sample.pdf"

    def make_pdf(self, *texts):
        with fitz.open() as doc:
            for text in texts:
                page = doc.new_page()
                if text:
                    page.insert_text((48, 64), text)
            doc.save(self.source)

    def test_hybrid_cli_preserves_input_and_page_order(self):
        self.make_pdf("first-text", "", "last-text")
        before = self.source.read_bytes()
        script = pdf_runtime.__file__
        output = io.StringIO()
        with patch.object(sys, "argv", [script, str(self.source)]), redirect_stdout(output):
            runpy.run_path(script, run_name="__main__")
        report = json.loads(output.getvalue())
        self.assertEqual(report["kind"], "hybrid")
        self.assertEqual(report["total_pages"], 3)
        self.assertEqual(report["structured_pages"], 2)
        self.assertEqual(report["text_pages"], 2)
        self.assertEqual(report["image_pages"], 0)
        self.assertEqual(
            [(p["page"], p["layers"]) for p in report["pages"]],
            [(1, ["text"]), (2, []), (3, ["text"])],
        )
        for page in report["pages"]:
            self.assertEqual(page["probe_errors"], [])
            self.assertEqual(page["stream_deskew"], {
                "applicable": False, "reason": "preserve_hybrid_layers",
            })
        self.assertNotIn("first-text", output.getvalue())
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

    def test_digital_preserves_layers(self):
        self.make_pdf("text")
        report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["kind"], "digital")
        self.assertEqual(report["pages"][0]["stream_deskew"], {
            "applicable": False, "reason": "preserve_digital_layers",
        })

    def test_blank_is_not_a_confirmed_scan(self):
        self.make_pdf("")
        report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["kind"], "scanned")  # 保持原整卷分类
        self.assertEqual(report["pages"][0]["stream_deskew"], {
            "applicable": None, "reason": "no_layer_detected",
        })

    def test_image_only_candidate_in_scanned_document(self):
        self.make_pdf("")
        # 空元组只模拟资源列表非空，既不构造也不读取图像。
        with patch.object(fitz.Page, "get_images", return_value=[()]):
            report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["pages"][0]["layers"], ["image"])
        self.assertEqual(report["pages"][0]["stream_deskew"], {
            "applicable": True, "reason": "image_only_candidate",
        })

    def test_hybrid_protection_also_covers_image_only_candidate(self):
        self.make_pdf("text", "")
        with patch.object(fitz.Page, "get_images", side_effect=[[], [()]]):
            report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["kind"], "hybrid")
        self.assertEqual(report["image_pages"], 1)
        self.assertEqual(report["pages"][1]["layers"], ["image"])
        self.assertEqual(report["pages"][1]["stream_deskew"], {
            "applicable": False, "reason": "preserve_hybrid_layers",
        })

    def test_incomplete_probe_stays_unknown(self):
        self.make_pdf("")
        with patch.object(fitz.Page, "get_drawings", side_effect=RuntimeError):
            report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["pages"][0]["probe_errors"], ["vector"])
        self.assertEqual(report["pages"][0]["stream_deskew"], {
            "applicable": None, "reason": "incomplete_layer_probe",
        })


if __name__ == "__main__":
    unittest.main()
