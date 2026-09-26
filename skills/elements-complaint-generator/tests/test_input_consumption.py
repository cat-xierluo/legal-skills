#!/usr/bin/env python3
"""输入覆盖诊断和审计发现的最小回归；不依赖 LibreOffice。"""
import json
import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import fill_template as ft
import audit_input_consumption as input_audit
import smoke_render_longtext as matrix
from lxml import etree
from layout_gate import load_policy


def tiny_doc():
    return ft.DocParts({"word/document.xml": etree.ElementTree(etree.fromstring(
        f'<w:document xmlns:w="{ft.W_NS}"><w:body><w:p><w:r><w:t>标签：</w:t></w:r></w:p></w:body></w:document>'
    ))})


class ConsumptionTests(unittest.TestCase):
    def audit(self, elements, rules=()):
        return ft.apply_rules(tiny_doc(), rules, elements, audit_consumption=True)

    def test_global_known_but_unsupported_zero_false_and_unknown(self):
        elements = {"诉讼请求": {"医疗费": {"金额": 0}, "停止侵权": {"勾选": False}}}
        self.assertEqual(ft.find_unknown_fields(elements), [])
        result = self.audit(elements)
        self.assertEqual(result["unconsumed_inputs"], ["诉讼请求.停止侵权.勾选", "诉讼请求.医疗费.金额"])

    def test_free_anchor_and_second_agent_are_not_implicitly_exempt(self):
        e = {"勾选": {"含.点号的锚": ["错误选项", "另一选项"]},
             "当事人": {"委托诉讼代理人": [{}, {"姓名": "第二代理人"}]}}
        r = self.audit(e)
        self.assertIn("勾选.含.点号的锚.0", r["unconsumed_inputs"])
        self.assertIn("当事人.委托诉讼代理人.1.姓名", r["unconsumed_inputs"])

    def test_lie_returning_true_is_not_consumption(self):
        def rule(doc, e):
            e.get("内容")
            return True
        r = self.audit({"内容": "必须落位"}, [rule])
        self.assertEqual(r["unconsumed_inputs"], ["内容"])

    def test_final_replay_detects_later_overwrite(self):
        def write_input(doc, elements):
            if elements["内容"] is None:
                return False
            next(ft.iter_paragraphs(doc)).text = elements["内容"]
            return True
        def overwrite(doc, _elements):
            next(ft.iter_paragraphs(doc)).text = "固定覆盖"
            return True
        elements = {"内容": "应当保留"}
        for rules, expected in (([write_input], []), ([write_input, overwrite], ["内容"])):
            with self.subTest(overwritten=bool(expected)):
                doc = tiny_doc()
                template_parts = copy.deepcopy(doc.parts)
                result = ft.apply_rules(doc, rules, elements, audit_consumption=True)
                self.assertEqual(result["unconsumed_inputs"], [])
                with patch.object(ft, "merge_sections_and_normalize"):
                    actual = ft.find_final_unconsumed_inputs(
                        template_parts, lambda _elements: rules, elements,
                        result["input_consumption"], doc.parts, {},
                    )
                self.assertEqual(actual, expected)

    def test_partial_container_success_does_not_cover_other_fields(self):
        def rule(doc, e):
            values = e.get("组")
            values.get("遗漏")
            value = values.get("写入")
            if value:
                next(ft.iter_paragraphs(doc)).text = value
                return True
            return False
        r = self.audit({"组": {"写入": "甲", "遗漏": "乙"}}, [rule])
        self.assertEqual(r["unconsumed_inputs"], ["组.遗漏"])
        self.assertEqual(r["input_consumption"]["组.写入"]["status"], "output_effect_observed")

    def test_list_items_are_individually_attributed(self):
        def rule(doc, e):
            next(ft.iter_paragraphs(doc)).text = ",".join(str(v) for v in e["列表"])
            return True
        r = self.audit({"列表": [0, False, "三"]}, [rule])
        self.assertEqual(r["unconsumed_inputs"], [])

    def test_empty_is_not_business_input_and_audit_does_not_mutate_input(self):
        e = {"空": [None, "", {}, []], "值": "甲"}
        before = json.dumps(e)
        r = self.audit(e, [ft.make_text_replace_rule("值", "标签：")])
        self.assertEqual(r["unconsumed_inputs"], [])
        self.assertEqual(json.dumps(e), before)

    def test_default_path_does_not_reexecute_rules(self):
        calls = []
        def rule(doc, e):
            calls.append(1)
            return True
        ft.apply_rules(tiny_doc(), [rule], {"值": "甲"})
        self.assertEqual(calls, [1])

    def test_cli_reports_precise_path_without_values_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            source, report = Path(d) / "input.json", Path(d) / "report.json"
            source.write_text(json.dumps({"诉讼请求": {"医疗费": {"金额": "CONFIDENTIAL-123"}}}))
            cmd = [sys.executable, str(ROOT / "scripts/audit_input_consumption.py"),
                   "--case-type", "09-private-lending", "--elements", str(source), "--output", str(report)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)
            data = json.loads(report.read_text())
            self.assertEqual(data["needs_review"], ["诉讼请求.医疗费.金额"])
            self.assertNotIn("CONFIDENTIAL-123", report.read_text())
            before = report.read_bytes()
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(report.read_bytes(), before)

    def test_default_generator_rejects_known_but_unwritten_path_before_publish(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            source = folder / "09-elements.json"
            target = folder / "existing.docx"
            source.write_text(json.dumps({"case_type": "09-private-lending", "elements": {
                "诉讼请求": {"医疗费": {"金额": "PRIVATE-VALUE"}}
            }}, ensure_ascii=False))
            target.write_bytes(b"preserve-existing-target")
            cmd = [sys.executable, str(ROOT / "scripts/fill_template.py"),
                   "--case-type", "09-private-lending", "--elements", str(source),
                   "--output", str(target), "--layout-check", "off"]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 6, result.stderr)
            self.assertIn("诉讼请求.医疗费.金额", result.stderr)
            self.assertNotIn("PRIVATE-VALUE", result.stderr)
            self.assertEqual(target.read_bytes(), b"preserve-existing-target")

    def test_batch_inherits_strict_default(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / "09-elements.json").write_text(json.dumps({
                "case_type": "09-private-lending",
                "elements": {"诉讼请求": {"医疗费": {"金额": 0}}}
            }, ensure_ascii=False))
            result = subprocess.run([
                sys.executable, str(ROOT / "scripts/fill_template.py"),
                "--batch", str(folder), "--layout-check", "off"
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("诉讼请求.医疗费.金额", result.stdout + result.stderr)
            self.assertEqual(list(folder.glob("*.docx")), [])

    def test_explicit_ignore_requires_exact_path_and_reason(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            source, target = folder / "input.json", folder / "output.docx"
            base = {"elements": {"诉讼请求": {"医疗费": {"金额": 0}}}}
            cmd = [sys.executable, str(ROOT / "scripts/fill_template.py"),
                   "--case-type", "09-private-lending", "--elements", str(source),
                   "--output", str(target), "--layout-check", "off"]
            source.write_text(json.dumps({**base, "ignored_inputs": {
                "诉讼请求.医疗费.金额": "仅为上游筛选字段，不写入本案文书"
            }}, ensure_ascii=False))
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("显式忽略 1 个", result.stderr)
            self.assertTrue(target.exists())
            source.write_text(json.dumps({**base, "ignored_inputs": {
                "诉讼请求.医疗费.金额": ""
            }}, ensure_ascii=False))
            bad = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2, bad.stderr)

    def test_natural_person_metadata_ignore_requires_name_write(self):
        elements = {"当事人": {"原告": {"主体类型": "自然人", "姓名": "甲"}}}
        written = {"当事人.原告.姓名": {"status": "output_effect_observed"}}
        expected = {"当事人.原告.主体类型": "抽取器的自然人路由元数据；对应姓名已写入自然人槽"}
        self.assertEqual(ft.case_contract_ignores("09-private-lending", elements, written), expected)
        self.assertEqual(ft.case_contract_ignores("07-house-sale", elements, written), {})
        self.assertEqual(ft.case_contract_ignores("09-private-lending", elements, {}), {})
        elements["当事人"]["原告"]["主体类型"] = "法人"
        self.assertEqual(ft.case_contract_ignores("09-private-lending", elements, written), {})

    def test_audit_reports_case_contract_ignore_separately(self):
        elements = {"当事人": {"原告": {"主体类型": "自然人", "姓名": "甲"}}}
        report = input_audit.audit("09-private-lending", elements)
        path = "当事人.原告.主体类型"
        self.assertIn(path, report["ignored_paths"])
        self.assertNotIn(path, report["needs_review"])
        self.assertEqual(report["paths"][path]["status"], "ignored_by_case_contract")

    def test_case_type_mismatch_is_rejected_before_render(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            source, target = folder / "input.json", folder / "output.docx"
            source.write_text(json.dumps({"case_type": "07-house-sale", "elements": {}}))
            result = subprocess.run([
                sys.executable, str(ROOT / "scripts/fill_template.py"),
                "--case-type", "09-private-lending", "--elements", str(source),
                "--output", str(target), "--layout-check", "off",
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 6, result.stderr)
            self.assertIn("case_type", result.stderr)
            self.assertFalse(target.exists())


class LendingRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elements = json.loads((ROOT / "tests/fixtures/09-private-lending-sample.json").read_text())["elements"]
        tree, builder = ft.resolve_case("09-private-lending")
        cls.doc = ft.DocParts(ft.load_text_parts(tree))
        cls.result = ft.apply_rules(cls.doc, builder(cls.elements), cls.elements)
        cls.paras = [p.text for p in ft.iter_paragraphs(cls.doc)]
        cls.text = "\n".join(cls.paras)

    def test_roles_are_unique_and_agent_authority_is_written(self):
        self.assertEqual(self.text.count("姓名：张三"), 1)
        self.assertEqual(self.text.count("姓名：李四"), 1)
        self.assertEqual(self.text.count("姓名：王律师"), 1)
        self.assertIn("代理权限：一般授权□    特别授权☑", self.text)
        self.assertEqual(self.result["unresolved_inputs"], [])

    def test_lending_money_and_dates_survive(self):
        self.assertIn("截至2026年8月17日止，尚欠利息180000.00", self.text)
        self.assertIn("2023年5月12日，500000.00元", self.text)
        self.assertIn("710000.00", self.paras)
        self.assertEqual(self.text.count("人民币，下同；如外"), 1)

    def test_enum_is_not_truthy_checkbox(self):
        self.assertIn("提供方式：现金□    转账☑", self.text)
        self.assertNotIn("提供方式：现金☑", self.text)

    def test_criminal_signature_variants(self):
        for number in ("01", "02", "03"):
            with self.subTest(number=number):
                tree, builder = ft.resolve_case(number)
                doc = ft.DocParts(ft.load_text_parts(tree))
                e = {"具状人_签字_盖章": "测试具状人", "具状日期": "2026-09-27"}
                result = ft.apply_rules(doc, builder(e), e)
                self.assertEqual(result["unresolved_inputs"], [])
                text = "\n".join(p.text for p in ft.iter_paragraphs(doc))
                self.assertIn("具状人（签字）：测试具状人", text)
                self.assertIn("日期：2026年9月27日", text)


class CaseSpecificLeafTests(unittest.TestCase):
    def test_finance_lease_shared_date_contract_rejects_conflict(self):
        fixture = json.loads((ROOT / "tests/fixtures/12-lease-finance-sample.json").read_text())
        elements = fixture["elements"]
        report = input_audit.audit("12-lease-finance", elements)
        shared = "诉讼请求.违约金滞纳金.滞纳金.截至日期"
        self.assertEqual(report["status"], "OBSERVED")
        self.assertIn(shared, report["ignored_paths"])
        elements["诉讼请求"]["违约金滞纳金"]["滞纳金"]["截至日期"] = "2026-08-18"
        conflict = input_audit.audit("12-lease-finance", elements)
        self.assertIn(shared, conflict["needs_review"])

    def test_finance_lease_shared_date_survives_final_rule_chain(self):
        elements = json.loads((ROOT / "tests/fixtures/12-lease-finance-sample.json").read_text())["elements"]
        tree, builder = ft.resolve_case("12-lease-finance")
        doc = ft.DocParts(ft.load_text_parts(tree))
        original = copy.deepcopy(doc.parts)
        result = ft.apply_rules(doc, builder(elements), elements, audit_consumption=True)
        policy = load_policy(ROOT / "config/layout-policy.json", tree.name)
        ft.merge_sections_and_normalize(doc.parts, policy)
        self.assertEqual(ft.find_final_unconsumed_inputs(
            original, builder, elements, result["input_consumption"], doc.parts, policy,
        ), [])

    def test_cost_choice_is_scoped_to_its_heading(self):
        for case_type in ("07-house-sale", "11-lease", "12-lease-finance", "14-property"):
            for value, expected in ((True, "是☑ 否□"), (False, "是□ 否☑")):
                with self.subTest(case_type=case_type, value=value):
                    elements = {"诉讼请求": {"是否主张诉讼费用": value}}
                    tree, builder = ft.resolve_case(case_type)
                    doc = ft.DocParts(ft.load_text_parts(tree))
                    result = ft.apply_rules(doc, builder(elements), elements,
                                            audit_consumption=True)
                    self.assertNotIn("诉讼请求.是否主张诉讼费用", result["unconsumed_inputs"])
                    text = "\n".join(p.text for p in ft.iter_paragraphs(doc))
                    self.assertIn(expected, text)

    def test_lease_termination_date_is_written_in_date_slot(self):
        elements = {"诉讼请求": {"解除合同": {"勾选": True, "确认合同于": "2026-06-01"}}}
        tree, builder = ft.resolve_case("11-lease")
        doc = ft.DocParts(ft.load_text_parts(tree))
        result = ft.apply_rules(doc, builder(elements), elements, audit_consumption=True)
        self.assertNotIn("诉讼请求.解除合同.确认合同于", result["unconsumed_inputs"])
        text = "\n".join(p.text for p in ft.iter_paragraphs(doc))
        self.assertIn("确认合同于2026年6月1日解除", text)

    def test_lease_negative_choice_is_not_confused_with_missing_input(self):
        elements = {"诉讼请求": {"解除合同": {"勾选": False}}}
        tree, builder = ft.resolve_case("11-lease")
        doc = ft.DocParts(ft.load_text_parts(tree))
        result = ft.apply_rules(doc, builder(elements), elements, audit_consumption=True)
        self.assertNotIn("诉讼请求.解除合同.勾选", result["unconsumed_inputs"])
        self.assertIn("否☑", "\n".join(p.text for p in ft.iter_paragraphs(doc)))

    def test_securities_responsibility_scope_is_written(self):
        elements = {"诉讼请求": {"责任主体": {"勾选": True, "责任主体及责任范围": "某上市公司及董监高"}}}
        tree, builder = ft.resolve_case("16-securities-fraud")
        doc = ft.DocParts(ft.load_text_parts(tree))
        result = ft.apply_rules(doc, builder(elements), elements, audit_consumption=True)
        self.assertNotIn("诉讼请求.责任主体.责任主体及责任范围", result["unconsumed_inputs"])
        text = "\n".join(p.text for p in ft.iter_paragraphs(doc))
        self.assertIn("责任主体及责任范围：某上市公司及董监高", text)


class MatrixFailClosedTests(unittest.TestCase):
    def test_nonstress_failure_and_unknown_field_block_before_render(self):
        tree, _ = ft.resolve_case("09-private-lending")
        for result, elements in (({"details": [], "unresolved_inputs": ["具状人_签字_盖章"]}, {}),
                                 ({"details": [], "unresolved_inputs": []}, {"错字段": "甲"})):
            with self.subTest(elements=elements), tempfile.TemporaryDirectory() as d:
                with patch.object(matrix, "build_stress_elements", return_value=(elements, ["事实与理由.其他"])), \
                     patch.object(matrix, "apply_rules", return_value=result), \
                     patch.object(matrix, "merge_sections_and_normalize") as later:
                    report = matrix.render_one("09", tree.name, 1, Path(d), None, Path("unused-renderer"))
                    self.assertFalse(report["ok"])
                    later.assert_not_called()


if __name__ == "__main__":
    unittest.main()
