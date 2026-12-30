"""Synthetic factual-fidelity regressions for fallback extraction and rendering."""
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


class ExtractionFidelityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.source = self.folder / "合成输入.md"
        self.json = self.folder / "elements.json"
        self.output = self.folder / "合成候选.docx"

    def extract(self, text, case_type="09-private-lending"):
        self.source.write_text(text, encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "extract_from_markdown.py"),
                                 "--case-type", case_type, "--input", str(self.source),
                                 "--output", str(self.json)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(self.json.read_text(encoding="utf-8"))["elements"]

    def render(self, elements):
        self.json.write_text(json.dumps({"case_type": "09-private-lending", "elements": elements},
                                        ensure_ascii=False), encoding="utf-8")
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "fill_template.py"),
                               "--case-type", "09-private-lending", "--elements", str(self.json),
                               "--output", str(self.output), "--layout-check", "docx"],
                              capture_output=True, text=True)

    def test_loan_fallback_does_not_invent_facts_or_units(self):
        data = self.extract("# 合成民间借贷草稿\n原告：甲甲，男，1990年2月30日出生。\n被告：乙乙。\n"
                            "## 诉讼请求\n利率 0.5%；不主张诉讼费。\n"
                            "## 事实与理由\n借款期限：2099年1月1日起至2099年12月31日止。"
                            "月利率：0.5%。已还本金： 元。不存在逾期还款。\n")
        facts = data["事实与理由"]
        request = data["诉讼请求"]
        checks = [
            ("日期有效性", "出生日期" not in data["当事人"]["原告"]),
            ("无单位利率", "计算方式" not in request.get("利息", {})),
            ("不主张诉讼费", request.get("是否主张诉讼费用") is False),
            ("期限不自动推断到期", "是否到期" not in facts["借款期限"]),
            ("月利率", facts.get("借款利率") == {"数值": "0.5", "单位": "月"}),
            ("未知还款不等于零", "已还本金" not in facts.get("还款情况", {})),
            ("不存在逾期", facts.get("是否存在逾期还款", {}).get("勾选") is False),
            ("调解意愿缺失", data["对纠纷解决方式的意愿"] == {}),
        ]
        for name, ok in checks:
            with self.subTest(check=name):
                self.assertTrue(ok)

    def test_explicit_supported_facts_and_valid_dates_are_preserved(self):
        data = self.extract("# 合成民间借贷草稿\n原告：甲甲，男，2000年2月29日出生。\n被告：乙乙。\n"
                            "## 诉讼请求\n借款本金：10000元；年利率：12%；诉讼费由被告承担。\n"
                            "## 事实与理由\n借款期限：2099年1月1日起至2099年12月31日止。"
                            "是否到期：否。是否存在逾期还款：是。季利率：1.25%。"
                            "借款金额：人民币10,000.00元。已还本金：2,500.25元。\n"
                            "## 调解意愿\n不同意调解。\n## 具状\n具状人：甲甲\n2099年1月2日\n")
        facts = data["事实与理由"]
        self.assertEqual(data["当事人"]["原告"]["出生日期"], "2000-02-29")
        self.assertEqual(data["诉讼请求"]["本金"]["尚欠金额"], "10000")
        self.assertEqual(data["诉讼请求"]["利息"]["计算方式"], "按12%/年计算")
        self.assertTrue(data["诉讼请求"]["是否主张诉讼费用"])
        self.assertEqual(facts["借款期限"]["约定期限起"], "2099-01-01")
        self.assertEqual(facts["借款期限"]["约定期限止"], "2099-12-31")
        self.assertIs(facts["借款期限"]["是否到期"], False)
        self.assertIs(facts["是否存在逾期还款"]["勾选"], True)
        self.assertEqual(facts["借款利率"], {"数值": "1.25", "单位": "季"})
        self.assertEqual(facts["借款金额"]["约定"], "10000.00")
        self.assertEqual(facts["还款情况"]["已还本金"], "2500.25")
        self.assertEqual(data["对纠纷解决方式的意愿"], {"是否考虑先行调解": "否"})
        self.assertEqual(data["具状日期"], "2099-01-02")

    def test_uncertain_money_and_calendar_inputs_are_not_silently_normalized(self):
        data = self.extract("# 合成草稿\n原告：甲甲，出生日期：2000-02-291。\n被告：乙乙。\n"
                            "## 诉讼请求\n本金约100元；利息-200元。\n"
                            "## 事实与理由\n借款期限：2099年2月30日起至2099年12月31日止。"
                            "利率0.5%。\n## 具状\n具状人：甲甲\n2099年2月30日\n")
        self.assertNotIn("出生日期", data["当事人"]["原告"])
        self.assertNotIn("本金", data["诉讼请求"])
        self.assertNotIn("利息", data["诉讼请求"])
        self.assertNotIn("借款期限", data["事实与理由"])
        self.assertNotIn("借款利率", data["事实与理由"])
        self.assertNotIn("具状日期", data)

    def test_comma_qualified_loan_values_are_not_published_as_facts(self):
        for punctuation in ("，", ","):
            for qualifier in ("待核", "待确认", "该金额待核", "金额待核"):
                with self.subTest(punctuation=punctuation, qualifier=qualifier):
                    data = self.extract("# 合成草稿\n## 诉讼请求\n本金1000元" + punctuation + qualifier + "。\n")
                    self.assertNotIn("本金", data["诉讼请求"])
            data = self.extract("# 合成草稿\n## 诉讼请求\n月利率2%" + punctuation + "待确认。\n"
                                "## 事实与理由\n年利率3%" + punctuation + "该利率待核。\n")
            self.assertNotIn("利息", data["诉讼请求"])
            self.assertNotIn("借款利率", data["事实与理由"])
        data = self.extract("# 合成草稿\n## 诉讼请求\n本金1,000元。月利率2%。\n")
        self.assertEqual(data["诉讼请求"]["本金"]["尚欠金额"], "1000")
        self.assertEqual(data["诉讼请求"]["利息"]["计算方式"], "按2%/月计算")

    def test_direct_json_invalid_date_or_missing_rate_unit_refuses_publication(self):
        for fields in [
            {"借款利率": {"数值": "0.5"}},
            {"借款期限": {"约定期限起": "2099-02-30", "约定期限止": "2099-12-31"}},
            {"借款期限": {"约定期限起": "2099年2月30日", "约定期限止": "2099-12-31"}},
        ]:
            with self.subTest(fields=fields):
                sentinel = b"previous reviewed output"
                self.output.write_bytes(sentinel)
                result = self.render({"事实与理由": fields})
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.output.read_bytes(), sentinel)

    def test_direct_json_explicit_month_and_leap_day_are_rendered(self):
        result = self.render({"事实与理由": {
            "借款利率": {"数值": "0.5", "单位": "月"},
            "借款期限": {"约定期限起": "2096-02-29", "约定期限止": "2096-12-31"},
        }})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with zipfile.ZipFile(self.output) as doc:
            root = etree.fromstring(doc.read("word/document.xml"))
        text = ["".join(p.xpath(".//w:t/text()", namespaces=NS))
                for p in root.xpath(".//w:p", namespaces=NS)]
        self.assertTrue(any("利率0.5% / 月" in p for p in text))
        self.assertTrue(any("2096年2月29日起至2096年12月31日止" in p for p in text))

    def test_divorce_unknown_matters_are_not_inferred(self):
        data = self.extract("# 合成草稿\n原告：甲甲。\n被告：乙乙。\n"
                            "## 诉讼请求\n请求解除婚姻关系。\n", "05-divorce")
        self.assertEqual(data["对纠纷解决方式的意愿"], {})
        self.assertEqual(data["诉讼请求"], {})

    def test_divorce_explicit_negative_and_one_time_amount_are_not_reversed(self):
        data = self.extract("# 合成草稿\n原告：甲甲。\n被告：乙乙。\n"
                            "## 诉讼请求\n无共同财产。被告一次性支付抚养费2000元。"
                            "不主张诉讼费。\n", "05-divorce")
        request = data["诉讼请求"]
        self.assertEqual(request["夫妻共同财产"]["勾选"], "无财产")
        self.assertEqual(request["子女抚养费"]["金额及明细"], "一次性 2000 元")
        self.assertIs(request["是否主张诉讼费用"], False)
        self.assertNotIn("子女直接抚养", request)
        self.assertNotIn("探望权", request)

    def test_qualified_suffix_rate_and_uncertain_claims(self):
        data = self.extract("# 合成草稿\n原告：甲甲。\n被告：乙乙。\n"
                            "## 诉讼请求\n不主张律师费100元。借款本金100元（待核）。\n"
                            "## 事实与理由\n利率0.5%/月。\n")
        self.assertNotIn("是否主张实现债权的费用", data["诉讼请求"])
        self.assertNotIn("本金", data["诉讼请求"])
        self.assertEqual(data["事实与理由"]["借款利率"], {"数值": "0.5", "单位": "月"})


if __name__ == "__main__":
    unittest.main()
