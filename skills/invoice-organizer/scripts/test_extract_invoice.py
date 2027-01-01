"""提取器故障模拟及真实合成 PDF 清点回归，不使用真实发票。"""
import io
import shutil
import tempfile
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract_invoice as cli


class ExtractionTest(unittest.TestCase):
    def batch(self, responses):
        files = [Path(f"sample-{i}.pdf") for i in range(len(responses))]
        with patch.object(sys, "argv", ["extract", "synthetic"]), \
             patch.object(cli.shutil, "which", return_value="stub"), \
             patch.object(cli, "collect_pdfs", return_value=(files, [])), \
             patch.object(cli.subprocess, "run", side_effect=responses) as run, \
             patch.object(sys, "stdout", new_callable=io.StringIO) as out, \
             patch.object(sys, "stderr", new_callable=io.StringIO) as err:
            code = cli.main()
            self.assertEqual(run.call_count, len(files))
            return (0 if code is None else code), out.getvalue(), err.getvalue()

    def test_success_and_ocr(self):
        code, out, err = self.batch([subprocess.CompletedProcess([], 0, s) for s in ("完整文字", " \f\n")])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("完整文字", out)
        self.assertEqual(out.count("疑似扫描件"), 1)

    def test_missing_dependency_or_input(self):
        for dependency in (None, "stub"):
            with patch.object(sys, "argv", ["extract", "synthetic"]), \
                 patch.object(cli.shutil, "which", return_value=dependency), \
                 patch.object(cli, "collect_pdfs", return_value=([], [])), \
                 patch.object(cli.subprocess, "run") as run, \
                 patch.object(sys, "stdout", new_callable=io.StringIO) as out, \
                 self.assertRaises(SystemExit) as stop:
                cli.main()
            self.assertEqual(stop.exception.code, 1)
            self.assertIn("未找到 PDF" if dependency else "缺少依赖", out.getvalue())
            run.assert_not_called()

    def test_failures_discard_partial_text_and_continue(self):
        responses = [subprocess.CompletedProcess([], 1, " "), subprocess.CompletedProcess([], 3, "残缺文字"),
                     subprocess.CompletedProcess([], 0, "后续正常")]
        code, out, err = self.batch(responses)
        self.assertNotIn("残缺文字", out + err)
        self.assertNotIn("疑似扫描件", out)
        self.assertEqual(code, 1)
        self.assertEqual(out.count("提取失败"), 2)
        self.assertIn("后续正常", out)
        self.assertIn("2/3", err)
        self.assertEqual(err.splitlines()[1:], [f"- sample-{i}.pdf" for i in range(2)])

    def test_launch_error(self):
        code, out, err = self.batch([OSError("模拟错误")])
        self.assertEqual(code, 1)
        self.assertIn("提取失败", out)
        self.assertIn("1/1", err)


@unittest.skipUnless(shutil.which("pdftotext"), "实际 PDF 回归需要 pdftotext")
class ActualPdfIntakeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory = self.root / "invoices"
        self.directory.mkdir()
        self.pdf(self.directory / "bill-a.pdf", "FICTIONAL INVOICE A 12.34")
        self.pdf(self.directory / "bill-b.PDF", "FICTIONAL INVOICE B 56.78")

    @staticmethod
    def pdf(path, label):
        # A minimal, genuine text-layer PDF, with no real invoice data.
        stream = f"BT /F1 14 Tf 72 720 Td ({label}) Tj ET".encode("ascii")
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        ]
        data, offsets = bytearray(b"%PDF-1.4\n"), [0]
        for index, obj in enumerate(objects, 1):
            offsets.append(len(data))
            data.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
        xref = len(data)
        data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
        for offset in offsets[1:]:
            data.extend(f"{offset:010d} 00000 n \n".encode())
        data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
        path.write_bytes(data)

    def invoke(self, *inputs):
        script = Path(__file__).with_name("extract_invoice.py").resolve()
        return subprocess.run([sys.executable, str(script), *map(str, inputs)],
                              cwd=self.root, text=True, capture_output=True, check=False)

    def test_mixed_missing_explicit_input_is_not_complete(self):
        result = self.invoke("invoices/bill-a.pdf", "invoices/missing.pdf")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FICTIONAL INVOICE A", result.stdout)
        self.assertIn("invoices/missing.pdf", result.stderr)

    def test_directory_extension_case_and_nonrecursive(self):
        subdir = self.directory / "nested"
        subdir.mkdir()
        self.pdf(subdir / "nested.pdf", "FICTIONAL NESTED")
        result = self.invoke("invoices")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout.count("FICTIONAL INVOICE A"), 1)
        self.assertEqual(result.stdout.count("FICTIONAL INVOICE B"), 1)
        self.assertNotIn("FICTIONAL NESTED", result.stdout)

    def test_overlapping_relative_and_absolute_inputs_are_not_repeated(self):
        result = self.invoke("invoices", self.directory / "bill-a.pdf", "invoices/bill-a.pdf")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout.count("FICTIONAL INVOICE A"), 1)
        self.assertEqual(result.stdout.count("FICTIONAL INVOICE B"), 1)
        self.assertIn("[1/2]", result.stdout)
        self.assertIn("[2/2]", result.stdout)

    def test_empty_directory_and_unsupported_input_with_valid_pdf_are_not_complete(self):
        empty = self.root / "empty"
        empty.mkdir()
        (self.root / "notes.txt").write_text("not a receipt", encoding="utf-8")
        result = self.invoke("empty", "notes.txt", "invoices/bill-b.PDF")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FICTIONAL INVOICE B", result.stdout)
        self.assertIn("empty", result.stderr)
        self.assertIn("notes.txt", result.stderr)

    def test_distinct_paths_with_equal_bytes_are_not_collapsed(self):
        shutil.copyfile(self.directory / "bill-a.pdf", self.directory / "bill-copy.pdf")
        result = self.invoke("invoices")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout.count("FICTIONAL INVOICE A"), 2)
        self.assertEqual(result.stdout.count("FICTIONAL INVOICE B"), 1)

    def test_selection_and_extraction_errors_are_reported_separately(self):
        (self.directory / "incomplete.pdf").write_bytes(b"")
        result = self.invoke("invoices/bill-a.pdf", "invoices/missing.pdf", "invoices/incomplete.pdf")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FICTIONAL INVOICE A", result.stdout)
        self.assertNotIn("疑似扫描件", result.stdout)
        self.assertIn("输入清点未完成 1 项", result.stderr)
        self.assertIn("提取失败 1/2", result.stderr)
        self.assertIn("invoices/missing.pdf", result.stderr)
        self.assertIn("invoices/incomplete.pdf", result.stderr)

    def test_all_missing_input_reports_selection_error(self):
        result = self.invoke("not-found.pdf")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not-found.pdf", result.stderr)
        self.assertNotIn("FICTIONAL INVOICE", result.stdout)


if __name__ == "__main__":
    unittest.main()
