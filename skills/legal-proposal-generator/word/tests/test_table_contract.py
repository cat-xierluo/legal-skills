"""Validate client-facing fee/service tables through the real Word CLI."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile


WORD = Path(__file__).resolve().parents[1]
COVER = {"lawFirm": "示例律所", "title": "合成收费方案", "client": "示例企业",
         "lawyer": "合成律师", "date": "2099年1月1日"}
FRONT = ("---\nlaw_firm: 示例律所\nclient: 示例企业\nlawyer: 合成律师\n"
         "date: 2099年1月1日\n---\n# 合成收费方案\n")
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


class TableContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.output = self.root / "proposal.docx"
        self.env = os.environ.copy()
        if not self.env.get("NODE_PATH"):
            self.env["NODE_PATH"] = subprocess.check_output(["npm", "root", "-g"], text=True).strip()

    def run_render(self, table, markdown=False):
        path = self.root / ("proposal.md" if markdown else "proposal.json")
        path.write_text(FRONT + table if markdown else json.dumps({
            "cover": COVER, "blocks": [{"type": "table", **table}]
        }, ensure_ascii=False), encoding="utf-8")
        return subprocess.run(["node", str(WORD / "render.js"), "--input", str(path),
                               "--output", str(self.output)], env=self.env,
                              capture_output=True, text=True)

    def assert_bad(self, table, message, markdown=False):
        # A rejected source must not create a misleading deliverable or overwrite prior output.
        self.output.unlink(missing_ok=True)
        result = self.run_render(table, markdown)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse(self.output.exists())
        sentinel = b"existing reviewed output"
        self.output.write_bytes(sentinel)
        result = self.run_render(table, markdown)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_bytes(), sentinel)

    def test_rejects_missing_or_extra_fee_cells(self):
        for row in [["启动", "资料核查"], ["启动", "资料核查", "100元", "多余条件"]]:
            with self.subTest(row=row):
                self.assert_bad({"headers": ["阶段", "服务范围", "费用"], "rows": [row]},
                                "表格列数不一致")

    def test_rejects_non_text_cells_without_platform_error(self):
        for cell in [100, None, {"text": "100元"}]:
            with self.subTest(cell=cell):
                self.assert_bad({"headers": ["阶段", "费用"], "rows": [["启动", cell]]},
                                "表格单元格须为字符串")

    def test_rejects_invalid_percentage_widths(self):
        for widths in [[100], [100, 0], [110, -10], [30, 30], ["50", 50], None]:
            with self.subTest(widths=widths):
                self.assert_bad({"headers": ["阶段", "费用"], "rows": [["启动", "100元"]],
                                 "widths": widths}, "表格 widths")

    def test_rejects_inconsistent_markdown_separator(self):
        for separator in ["|---|---|", "|---|:|---|", "|---|--x|---|", "---|--x|---", "|abc|def|ghi|"]:
            with self.subTest(separator=separator):
                self.assert_bad("|阶段|服务范围|费用|\n" + separator + "\n|启动|资料核查|100元|",
                                "Markdown 表格分隔行", markdown=True)

    def test_valid_tables_preserve_empty_cells_and_amounts(self):
        cases = [
            ({"headers": ["阶段", "服务范围", "费用"],
              "rows": [["启动", "", "100元"], ["交付", "资料核查", "200元"]],
              "widths": [30, 40, 30]}, False),
            ("|阶段|服务范围|费用|\n|:---|---:|:---:|\n|启动||100元|\n|交付|资料核查|200元|", True),
        ]
        for table, markdown in cases:
            with self.subTest(markdown=markdown):
                result = self.run_render(table, markdown)
                self.assertEqual(result.returncode, 0, result.stderr)
                with zipfile.ZipFile(self.output) as package:
                    xml = ET.fromstring(package.read("word/document.xml"))
                body = xml.findall(".//w:tbl", NS)[-1]
                rows = [[ "".join(cell.itertext()) for cell in row.findall("w:tc", NS)]
                        for row in body.findall("w:tr", NS)]
                self.assertEqual(rows, [["阶段", "服务范围", "费用"],
                                        ["启动", "", "100元"], ["交付", "资料核查", "200元"]])


if __name__ == "__main__":
    unittest.main()
