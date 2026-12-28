"""层报告回归。探测替身只用内存标记，另组集成测试使用文本页和空白页。"""

import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import pdf_runtime


class LayerProbeTests(unittest.TestCase):
    """只替换各层探测结果，由实际分类函数生成页表和整卷策略。"""

    @staticmethod
    def page(*, text="", image=False):
        page = Mock(first_annot=None)
        page.get_text.return_value = text
        page.get_drawings.return_value = []
        page.get_images.return_value = ["marker"] if image else []
        return page

    @staticmethod
    def classify(*pages):
        fitz = Mock()
        fitz.open.return_value = nullcontext(pages)
        with patch.dict(sys.modules, fitz=fitz):
            return pdf_runtime.classify_pdf_layer_content("fixture")

    def assert_protected_pages(self, report, expected):
        self.assertEqual(report["kind"], "hybrid")
        self.assertEqual(report["total_pages"], len(expected))
        self.assertEqual(
            [(p["page"], p["layers"], p["probe_errors"]) for p in report["pages"]],
            expected,
        )
        for page in report["pages"]:
            self.assertEqual(page["stream_deskew"], {
                "applicable": False, "reason": "preserve_hybrid_layers",
            })

    def test_last_text_failure_protects_whole_document(self):
        last = self.page()
        last.get_text.side_effect = RuntimeError("p2 text")
        report = self.classify(self.page(image=True), last)
        self.assert_protected_pages(report, [(1, ["image"], []), (2, [], ["text"])])
        self.assertEqual(report["text_pages"], 0)
        self.assertEqual(report["structured_pages"], 0)
        self.assertEqual(report["image_pages"], 1)

    def test_middle_text_failure_keeps_other_layers_and_following_page(self):
        middle = self.page(image=True)
        middle.get_text.side_effect = RuntimeError("p2 text")
        report = self.classify(self.page(image=True), middle, self.page(text="word"))
        self.assert_protected_pages(report, [
            (1, ["image"], []), (2, ["image"], ["text"]), (3, ["text"], []),
        ])
        self.assertEqual(report["text_pages"], 1)
        self.assertEqual(report["structured_pages"], 1)
        self.assertEqual(report["image_pages"], 2)

    def test_text_and_vector_failures_on_image_page_stay_protected(self):
        page = self.page(image=True)
        page.get_text.side_effect = ValueError("text")
        page.get_drawings.side_effect = RuntimeError("vector")
        report = self.classify(page)
        self.assert_protected_pages(report, [(1, ["image"], ["text", "vector"])])

    def test_vector_failure_alone_keeps_scanned_page_decisions(self):
        last = self.page(image=True)
        last.get_drawings.side_effect = RuntimeError("vector")
        report = self.classify(self.page(image=True), last)
        self.assertEqual(report["kind"], "scanned")
        first, second = report["pages"]
        self.assertEqual(first["stream_deskew"], {
            "applicable": True, "reason": "image_only_candidate",
        })
        self.assertEqual(second["probe_errors"], ["vector"])
        self.assertEqual(second["stream_deskew"], {
            "applicable": None, "reason": "incomplete_layer_probe",
        })


class LayerProfileTests(unittest.TestCase):
    def setUp(self):
        import fitz

        self.fitz = fitz
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.source = Path(workspace.name) / "sample.pdf"

    def make_pdf(self, *texts):
        with self.fitz.open() as doc:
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
        with patch.object(self.fitz.Page, "get_images", return_value=[()]):
            report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["pages"][0]["layers"], ["image"])
        self.assertEqual(report["pages"][0]["stream_deskew"], {
            "applicable": True, "reason": "image_only_candidate",
        })

    def test_hybrid_protection_also_covers_image_only_candidate(self):
        self.make_pdf("text", "")
        with patch.object(self.fitz.Page, "get_images", side_effect=[[], [()]]):
            report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["kind"], "hybrid")
        self.assertEqual(report["image_pages"], 1)
        self.assertEqual(report["pages"][1]["layers"], ["image"])
        self.assertEqual(report["pages"][1]["stream_deskew"], {
            "applicable": False, "reason": "preserve_hybrid_layers",
        })

    def test_incomplete_probe_stays_unknown(self):
        self.make_pdf("")
        with patch.object(self.fitz.Page, "get_drawings", side_effect=RuntimeError):
            report = pdf_runtime.classify_pdf_layer_content(self.source)
        self.assertEqual(report["pages"][0]["probe_errors"], ["vector"])
        self.assertEqual(report["pages"][0]["stream_deskew"], {
            "applicable": None, "reason": "incomplete_layer_probe",
        })


if __name__ == "__main__":
    unittest.main()
