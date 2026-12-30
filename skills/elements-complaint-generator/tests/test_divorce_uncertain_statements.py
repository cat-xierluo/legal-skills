"""Pure synthetic regression for explicit, negative and uncertain 05 assertions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import unittest
import zipfile
from lxml import etree

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


class DivorceStatementFidelity(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.source = self.directory / "synthetic.md"
        self.json = self.directory / "synthetic.json"
        self.output = self.directory / "synthetic.docx"

    def extract(self, statements):
        self.source.write_text("# 合成草稿\n原告：甲甲。\n被告：乙乙。\n"
                               "## 诉讼请求\n" + statements + "\n", encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "extract_from_markdown.py"),
                                 "--case-type", "05-divorce", "--input", str(self.source),
                                 "--output", str(self.json)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(self.json.read_text(encoding="utf-8"))["elements"]["诉讼请求"], result.stderr + result.stdout

    def render(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "fill_template.py"),
                                 "--case-type", "05-divorce", "--elements", str(self.json),
                                 "--output", str(self.output), "--layout-check", "docx"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with zipfile.ZipFile(self.output) as package:
            root = etree.fromstring(package.read("word/document.xml"))
        return ["".join(p.xpath(".//w:t/text()", namespaces=NS)) for p in root.xpath(".//w:p", namespaces=NS)]

    def test_custody_and_visitation_preserve_only_clear_statements(self):
        for text, field in [
            ("婚生子甲小一不由原告直接抚养。", "子女直接抚养"),
            ("婚生子甲小一由原告直接抚养，待核。", "子女直接抚养"),
            ("婚生子甲小一由原告直接抚养。婚生子甲小一由被告直接抚养。", "子女直接抚养"),
            ("被告每月探望，待确认。", "探望权"),
            ("被告不每月探望。", "探望权"),
            ("被告每月探望。原告每月探望。", "探望权"),
        ]:
            with self.subTest(text=text):
                request, output = self.extract(text)
                self.assertNotIn(field, request)
                self.assertIn("待核", output)
        request, _ = self.extract("婚生子甲小一由原告直接抚养。被告每月探望。")
        self.assertEqual(request["子女直接抚养"]["子女1"]["归属"], "原告")
        self.assertEqual(request["探望权"]["行使主体"], "被告")
        rendered = self.render()
        self.assertTrue(rendered)

    def test_negative_and_uncertain_ownership_do_not_assert_an_owner(self):
        for text in ["房屋不归原告所有。", "房屋归原告所有（待核）。",
                     "房屋归原告所有，待核。", "房屋归原告所有。房屋归被告所有。",
                     "房屋归原告所有。该归属待核。",
                     "房屋归原告所有。房屋不归原告所有。"]:
            with self.subTest(text=text):
                request, output = self.extract(text)
                self.assertNotIn("夫妻共同财产", request)
                self.assertIn("房屋", output)
                self.assertIn("待核", output)
                rendered = self.render()
                self.assertFalse(any("房屋归原告所有☑" in p or "房屋归被告所有☑" in p for p in rendered))

    def test_uncertain_negative_or_conflicting_expense_does_not_assert_payment(self):
        for text in ["被告一次性支付抚养费2000元（待核）。",
                     "被告一次性支付抚养费2000元，待确认。",
                     "被告一次性支付抚养费2000元。该金额待核。",
                     "被告不支付抚养费2000元。",
                     "被告每月支付抚养费2000元。被告每月支付抚养费3000元。",
                     "被告一次性支付抚养费2000元。无子女抚养费问题。"]:
            with self.subTest(text=text):
                request, output = self.extract(text)
                self.assertNotIn("子女抚养费", request)
                self.assertIn("子女抚养费", output)
                self.assertIn("待核", output)
                rendered = self.render()
                self.assertFalse(any("2000 元" in p or "3000 元" in p for p in rendered))

    def test_explicit_ownership_and_payment_period_keep_exact_value(self):
        for period, amount in [("一次性", "2000"), ("每月", "2,000.25"), ("按月", "900")]:
            with self.subTest(period=period, amount=amount):
                request, _ = self.extract(f"1. 房屋归原告所有。2. 被告{period}支付抚养费{amount}元。")
                self.assertEqual(request["夫妻共同财产"]["房屋"]["归属"], "原告")
                self.assertEqual(request["子女抚养费"]["金额及明细"],
                                 f"{period} {amount.replace(',', '')} 元")
                rendered = self.render()
                self.assertTrue(any(f"{period} {amount.replace(',', '')} 元" in p for p in rendered))

    def test_conflicting_or_uncertain_overall_property_scope_is_omitted(self):
        for text in ["有夫妻共同财产。无共同财产。房屋归原告所有。",
                     "夫妻共同财产待核。房屋归原告所有。"]:
            with self.subTest(text=text):
                request, output = self.extract(text)
                self.assertNotIn("夫妻共同财产", request)
                self.assertIn("共同财产", output)
                self.assertIn("待核", output)

    def test_unrelated_clear_property_remains_after_ambiguous_ownership(self):
        request, output = self.extract("房屋不归原告所有。汽车归被告所有。")
        prop = request["夫妻共同财产"]
        self.assertNotIn("房屋", prop)
        self.assertEqual(prop["汽车"]["归属"], "被告")
        self.assertIn("房屋", output)


if __name__ == "__main__":
    unittest.main()
