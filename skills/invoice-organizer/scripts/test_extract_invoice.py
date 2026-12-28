"""仅模拟路径及提取器；不打开 PDF 或运行外部命令。"""
import io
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
             patch.object(cli, "collect_pdfs", return_value=files), \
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
                 patch.object(cli, "collect_pdfs", return_value=[]), \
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


if __name__ == "__main__":
    unittest.main()
