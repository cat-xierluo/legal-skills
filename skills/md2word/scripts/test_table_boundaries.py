"""Synthetic end-to-end regressions for Markdown table/block boundaries."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.oxml.ns import qn

SCRIPT = Path(__file__).with_name("md2word.py")


class TableBoundaryTest(unittest.TestCase):
    def convert(self, content):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "source.md"
            output = Path(folder) / "converted.docx"
            source.write_text(content, encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), str(source), str(output),
                                     "--preset=legal"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.is_file(), result.stdout + result.stderr)
            return Document(output)

    def test_plain_pipe_text_without_table_delimiter_is_not_lost_or_retyped(self):
        for content in [
            "合同例外：甲方 | 乙方\n",
            "风险：甲方 | 乙方\n条件：待核 | 不确认\n",
        ]:
            with self.subTest(content=content):
                doc = self.convert(content)
                self.assertEqual(len(doc.tables), 0)
                self.assertEqual([p.text for p in doc.paragraphs], content.splitlines())

    def test_escaped_pipe_is_literal_and_keeps_fee_in_correct_column(self):
        doc = self.convert("| 条件 | 费用 |\n|---|---|\n| 甲\\|乙 | 100元 |\n"
                           "| 末尾\\| | 200元 |\n| | 300元 |\n")
        self.assertEqual(len(doc.tables), 1)
        self.assertEqual([[c.text for c in r.cells] for r in doc.tables[0].rows],
                         [["条件", "费用"], ["甲|乙", "100元"],
                          ["末尾|", "200元"], ["", "300元"]])

    def test_next_blocks_are_not_consumed_by_table(self):
        doc = self.convert("| 事项 | 费用 |\n|---|---|\n| 核对 | 100元 |\n---\n"
                           "## 交付 | 例外\n- 条件 | 经核对\n> 引文 | 经确认\n")
        self.assertEqual([[c.text for c in r.cells] for r in doc.tables[0].rows],
                         [["事项", "费用"], ["核对", "100元"]])
        text = [p.text for p in doc.paragraphs]
        self.assertIn("交付 | 例外", text)
        self.assertTrue(any("条件 | 经核对" in p for p in text))
        self.assertTrue(any("引文 | 经确认" in p for p in text))
        self.assertTrue(any(p._p.find(".//" + qn("w:pBdr")) is not None for p in doc.paragraphs))

    def test_explicit_blocks_terminate_table_even_without_blank_line(self):
        for block, expected in [
            ("## 交付 | 例外", "交付 | 例外"),
            ("- 条件 | 经核对", "条件 | 经核对"),
            ("> 引文 | 经确认", "引文 | 经确认"),
        ]:
            with self.subTest(block=block):
                doc = self.convert("| 事项 | 费用 |\n|---|---|\n| 核对 | 100元 |\n" + block + "\n")
                self.assertEqual([[c.text for c in r.cells] for r in doc.tables[0].rows],
                                 [["事项", "费用"], ["核对", "100元"]])
                self.assertTrue(any(expected in p.text for p in doc.paragraphs))

    def test_heading_list_and_quote_with_pipes_without_table(self):
        doc = self.convert("## 阶段 | 补充\n- 条件 | 已核对\n> 备注 | 待确认\n")
        self.assertEqual(len(doc.tables), 0)
        text = [p.text for p in doc.paragraphs]
        self.assertIn("阶段 | 补充", text)
        self.assertTrue(any("条件 | 已核对" in p for p in text))
        self.assertTrue(any("备注 | 待确认" in p for p in text))

    def test_valid_no_outer_pipe_table_preserves_delimiter_like_data(self):
        doc = self.convert("事项 | 费用\n:--- | ---:\n核查 | 100元\n--- | ---\n")
        self.assertEqual([[c.text for c in r.cells] for r in doc.tables[0].rows],
                         [["事项", "费用"], ["核查", "100元"], ["---", "---"]])

    def test_invalid_separator_does_not_turn_prose_into_table(self):
        for content in ["事项 | 费用\n|---|---|---|\n", "事项 | 费用\n|---|:|\n"]:
            with self.subTest(content=content):
                doc = self.convert(content)
                self.assertEqual(len(doc.tables), 0)
                self.assertEqual([p.text for p in doc.paragraphs], content.splitlines())


if __name__ == "__main__":
    unittest.main()
