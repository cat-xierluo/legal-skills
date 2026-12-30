"""报告完整性复核回归测试。

对应 legal-skill-evaluation T-401 的两例 report 完整性缺陷：
- CONTRACT-MICRO-REPORT-FIELD-COLLAPSE：最终报告字段塌缩（14 处待补占位 + 1 处空法律依据）。
- CONTRACT-MICRO-PRODUCER-SELF-SUCCESS：生产器渲染无异常即自报成功（退出码 0），
  未由独立 checker 拦截，导致回归被错误关闭。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

SKILL_ROOT = Path(__file__).resolve().parents[2]
# 纯文本回归直接加载报告检查器，避免经 scripts 包入口加载文档处理依赖。
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
try:
    from report.integrity import (
        MAX_MISSING_PLACEHOLDERS,
        check_delivery_integrity,
        check_plan_integrity,
        check_report_integrity,
    )
finally:
    sys.path.pop(0)

COLLAPSED_PLAN = {
    "meta": {"contract_name": "脱敏许可合同", "party_role": "中立"},
    "summary": {},
    "findings": [
        {
            "id": "R001",
            "risk_level": "P0",
            "suggestion": "专利号、权利人和权利状态均未填写，应列为签署前置条件。",
            "target_text": "许可标的：____",
            "revised_text": "许可标的：专利号及权利状态待核验",
        }
    ],
}


class LegalBasisCoverageTests(unittest.TestCase):
    """手写 Markdown 仅检验检查器，不假定渲染器会生成错位字段。"""

    @staticmethod
    def _report(first: str, second: str) -> str:
        return (
            "## 四、详细审查意见\n\n"
            f"### 1. 意见甲\n{first}\n\n"
            f"### 2. 意见乙\n{second}\n\n"
            "## 五、声明\n"
        )

    def test_two_findings(self) -> None:
        a, b, c = "模拟依据甲", "模拟依据乙", "模拟依据丙"
        first, second = f"- 法律依据：{a}", f"- 法律依据：{b}"
        two_lines = f"{first}\n{second}"
        placeholders = ["待补充", "未提及"]
        joined = "- 法律依据：待补充；未提及"
        # 计划与报告独立构造。最后两列分别是两层的预期结果。
        cases = [
            ("逐项有效", a, b, first, second, True, True),
            ("单占位", a, "待补充", first, "- 法律依据：待补充", False, False),
            ("纯占位列表与拼接行", a, placeholders, first, joined, False, False),
            ("均缺乙", a, None, first, "", False, False),
            ("甲同一行列两条", [a, b], None, f"{first}；{b}", "", False, False),
            ("甲两行且计划缺乙", [a, b], None, two_lines, "", False, False),
            ("甲两行但计划完整", a, b, two_lines, "", True, False),
            ("仅报告缺乙", a, b, first, "", True, False),
            ("甲两行乙一行", [a, c], b, f"{first}\n- 法律依据：{c}", second, True, True),
            ("仅计划纯占位", a, placeholders, first, second, False, True),
            ("仅报告纯占位", a, b, first, joined, True, False),
            ("两层带框", a, "【待补充】", first, "- 法律依据：【待补充】", False, False),
            ("仅计划带框", a, "【待补充】", first, second, False, True),
            ("仅报告带框", a, b, first, "- 法律依据：【待补充】", True, False),
            ("仅计划嵌套框", a, "{{待补充}}", first, second, False, True),
            ("仅报告嵌套框", a, b, first, "- 法律依据：｛〖待补充〗｝", True, False),
            ("仅计划长占位", a, ["依据待补", "依据待补充"], first, second, False, True),
            ("仅报告长占位", a, b, first, "- 法律依据：待补充 依据待补充", True, False),
            ("列表末项带框", a, ["待补充", "【未提及】"], first, "- 法律依据：待补充；【未提及】", False, False),
            ("空格拼接", a, "待补充 未提及", first, "- 法律依据：待补充 未提及", False, False),
            ("缩进续行仍为占位", a, placeholders, first, "- 法律依据：待补充\n  未提及", False, False),
            ("含依据的列表", a, ["未提及", b], first, f"- 法律依据：未提及；{b}", True, True),
            ("共用依据", a, a, first, first, True, True),
            ("仅对调两项依据文字", a, b, second, first, True, True),
        ]
        for name, left, right, row_a, row_b, plan_ok, report_ok in cases:
            with self.subTest(name=name):
                findings = [{"id": "A", "legal_basis": left}, {"id": "B"}]
                if right is not None:
                    findings[1]["legal_basis"] = right
                plan = {"findings": findings}
                report = self._report(row_a, row_b)
                result = check_delivery_integrity(plan, report)
                self.assertEqual(check_plan_integrity(plan), result["plan"])
                self.assertEqual(check_report_integrity(report), result["report"])
                self.assertEqual(plan_ok, result["plan"]["passed"])
                self.assertEqual([] if plan_ok else ["B"], result["plan"]["missing_legal_basis_ids"])
                self.assertEqual(report_ok, result["report"]["passed"])
                self.assertEqual(0 if report_ok else 1, result["report"]["empty_legal_basis_count"])
                self.assertEqual(plan_ok and report_ok, result["passed"])

    def test_paired_markers_and_whitespace_only_affect_basis_coverage(self) -> None:
        for value, valid, placeholders in (
            ("【待补充】", False, 0),
            ("{待补充}", False, 1),
            ("{{待补充}}", False, 1),
            ("｛待补充｝", False, 1),
            ("〖待补充〗", False, 1),
            ("【依据待补】", False, 0),
            ("【依据待补充】", False, 0),
            ("待补充 依据待补充", False, 2),
            ("依据待补依据待补充待补未提及", False, 1),
            ("〖{{依据待补；\n  ｛依据待补充｝}}〗", False, 1),
            ("【待补充；未提及】", False, 0),
            ("（待补充\u3000[未提及]）", False, 1),
            ("待补充未提及", False, 1),
            ("待 补\t(依据待补) 未提及", False, 0),
            ("【模拟依据乙】", True, 0),
            ("模拟依据乙【附录待补充】", True, 0),
            ("【待补充】 模拟依据乙", True, 0),
            ("待补充 未提及该项的模拟依据", True, 1),
            ("{模拟规范乙}", True, 0),
            ("依据待补充的清单参见模拟规范乙", True, 1),
            ("{{待补充}}《模拟规范》", True, 1),
            ("〖依据待补充 第九条〗", True, 1),
            ("{待补充｝", True, 1),
            ("〖{待补充〗}", True, 1),
            ("{{待补充}", True, 1),
            ("【待补充）", True, 1),  # 不把不匹配的符号当成外框剥掉。
        ):
            with self.subTest(value=value):
                plan = {"findings": [{"legal_basis": "模拟依据甲"}, {"id": "B", "legal_basis": value}]}
                report = self._report("- 法律依据：模拟依据甲", f"- 法律依据：{value}")
                result = check_delivery_integrity(plan, report)
                self.assertEqual(valid, result["passed"])
                self.assertEqual([] if valid else ["B"], result["plan"]["missing_legal_basis_ids"])
                self.assertEqual(2 if valid else 1, result["report"]["legal_basis_count"])
                self.assertEqual(placeholders, result["report"]["missing_placeholder_count"])
                if not valid:
                    self.assertIn("详细审查意见第 2 项缺少法律依据", result["report"]["problems"])

    def test_long_placeholder_sequence_requires_full_coverage(self) -> None:
        words = "依据待补充待补依据待补待补充" * 1024
        for suffix in ("", "《模拟规范》第九条"):
            with self.subTest(suffix=suffix):
                value = f"【{words}{suffix}】"
                plan = {"findings": [{"legal_basis": "模拟甲"}, {"legal_basis": value}]}
                report = self._report("- 法律依据：模拟甲", f"- 法律依据：{value}")
                result = check_delivery_integrity(plan, report)
                self.assertEqual(0, result["report"]["missing_placeholder_count"])
                self.assertEqual(bool(suffix), result["plan"]["passed"])
                self.assertEqual(bool(suffix), result["report"]["passed"])

    def test_detail_numbers_are_independent_of_titles_and_plan_ids(self) -> None:
        plan = {"findings": [
            {"id": "B", "title": "意见乙", "legal_basis": "模拟乙"},
            {"id": "A", "title": "意见甲", "legal_basis": "模拟甲"},
        ]}
        report = self._report("- 法律依据：模拟甲", "- 法律依据：模拟乙")
        for heading in ("1. 意见甲", "1. 意见乙", "3. 意见乙"):
            with self.subTest(heading=heading):
                result = check_delivery_integrity(plan, report.replace("2. 意见乙", heading))
                self.assertTrue(result["plan"]["passed"])
                self.assertFalse(result["report"]["passed"])
                self.assertFalse(result["passed"])
                self.assertEqual(2, result["report"]["legal_basis_count"])
                self.assertEqual(0, result["report"]["empty_legal_basis_count"])
                self.assertIn("第 2 项", result["problems"][0])
                self.assertIn("编号", result["problems"][0])
        same_title = report.replace("意见乙", "意见甲")
        self.assertTrue(check_delivery_integrity(plan, same_title)["passed"])
        mixed = report.replace("1. ", "").replace("2. ", "1. ")
        self.assertTrue(check_delivery_integrity(plan, mixed)["passed"])
        self.assertTrue(check_delivery_integrity(plan, mixed.replace("1. ", ""))["passed"])

    def test_placeholder_separators_and_non_text_values(self) -> None:
        for value in ("待补 ; 依据待补； / ", "未提及/待补充；待 补", "未提及、待补充"):
            with self.subTest(value=value):
                report = self._report(f"- 法律依据：{value}", "- 法律依据：模拟依据乙")
                self.assertFalse(check_report_integrity(report)["passed"])
                self.assertFalse(check_plan_integrity({"risks": [{"legal_basis": value}]})["passed"])
        for value in ({"title": "模拟依据"}, [None, {}, "待补"], [["未提及"]], False, 42):
            with self.subTest(value=value):
                result = check_plan_integrity({"risks": [{"legal_basis": value}]})
                self.assertEqual(["R001"], result["missing_legal_basis_ids"])

    def test_blank_basis_does_not_consume_another_field_or_heading(self) -> None:
        for suffix in ("", "\n- 审查意见：示例", "\n\n- 建议修改：示例", "\n  - 风险等级：示例"):
            with self.subTest(suffix=suffix):
                report = self._report("- 法律依据： \t" + suffix, "- 法律依据：模拟依据乙")
                result = check_report_integrity(report.replace("\n", "\r\n"))
                self.assertFalse(result["passed"])
                self.assertEqual(1, result["legal_basis_count"])
                self.assertEqual(1, result["empty_legal_basis_count"])

    def test_valid_basis_lines_are_counted_but_cannot_cover_other_findings(self) -> None:
        report = self._report("- 法律依据：模拟依据甲\n- 法律依据：模拟依据丙", "")
        result = check_report_integrity(report)
        self.assertEqual(2, result["legal_basis_count"])
        self.assertEqual(1, result["empty_legal_basis_count"])
        self.assertFalse(result["passed"])

    def test_substantive_references_and_semicolons(self) -> None:
        quote = "《模拟规范》第一条（原文含分号；并提及待补充事项）"
        plan = {"risks": [{"legal_basis": ["未提及", quote]}, {"legal_basis": "模拟乙\n模拟丙"}]}
        report = self._report(f"- 法律依据：未提及；{quote}", "- 法律依据：模拟乙\n模拟丙")
        self.assertTrue(check_delivery_integrity(plan, report)["passed"])

    def test_indented_continuation_belongs_to_its_basis_only(self) -> None:
        report = self._report("- 法律依据：\n  模拟依据甲", "- 法律依据：未提及\n  模拟依据乙")
        result = check_report_integrity(report)
        self.assertTrue(result["passed"])
        self.assertEqual(2, result["legal_basis_count"])

    def test_paired_markers_can_span_an_indented_continuation(self) -> None:
        for continuation, valid in (("未提及", False), ("模拟依据乙", True)):
            with self.subTest(continuation=continuation):
                value = f"【待补充\n  {continuation}】"
                plan = {"findings": [{"legal_basis": "模拟甲"}, {"legal_basis": value}]}
                report = self._report("- 法律依据：模拟甲", f"- 法律依据：{value}").rstrip()
                for text in (report, report.removesuffix("\n\n## 五、声明")):
                    result = check_delivery_integrity(plan, text)
                    self.assertEqual(valid, result["plan"]["passed"])
                    self.assertEqual(valid, result["report"]["passed"])
                    self.assertEqual(1 + int(valid), result["report"]["legal_basis_count"])

    def test_basis_outside_finding_is_ignored(self) -> None:
        report = (
            "## 四、详细审查意见\n- 法律依据：节首文字\n"
            "### 1. 意见甲\n- 法律依据：未提及\n"
            "## 五、声明\n- 法律依据：声明文字\n"
        )
        result = check_report_integrity(report)
        self.assertFalse(result["passed"])
        self.assertEqual(0, result["legal_basis_count"])

    def test_delivery_detects_omitted_finding(self) -> None:
        plan = {"findings": [{"legal_basis": "模拟甲"}, {"legal_basis": "模拟乙"}]}
        report = "## 四、详细审查意见\n### 1. 意见甲\n- 法律依据：模拟甲\n## 五、声明"
        result = check_delivery_integrity(plan, report)
        self.assertTrue(result["report"]["passed"])
        self.assertFalse(result["passed"])


class ReportIntegrityTests(unittest.TestCase):
    def test_collapsed_report_is_rejected(self) -> None:
        report = "\n".join(["- 字段：未提及/待补充"] * (MAX_MISSING_PLACEHOLDERS + 1))
        result = check_report_integrity(report)
        self.assertFalse(result["passed"])
        self.assertEqual(MAX_MISSING_PLACEHOLDERS + 1, result["missing_placeholder_count"])

    def test_empty_legal_basis_is_rejected(self) -> None:
        report = "## 四、详细审查意见\n\n### 1. 测试风险\n\n- 风险概述：测试\n\n## 五、声明\n"
        result = check_report_integrity(report)
        self.assertFalse(result["passed"])
        self.assertEqual(1, result["empty_legal_basis_count"])

    def test_plan_finding_without_legal_basis_is_rejected(self) -> None:
        result = check_plan_integrity(COLLAPSED_PLAN)
        self.assertFalse(result["passed"])
        self.assertEqual(["R001"], result["missing_legal_basis_ids"])

    def test_legal_basis_placeholder_is_rejected(self) -> None:
        plan = json.loads(json.dumps(COLLAPSED_PLAN))
        plan["findings"][0]["legal_basis"] = "待补充"
        report = (
            "## 四、详细审查意见\n\n### 1. 测试风险\n\n"
            "- 法律依据：待补充\n\n## 五、声明\n"
        )
        result = check_delivery_integrity(plan, report)
        self.assertFalse(result["passed"])
        self.assertEqual(["R001"], result["plan"]["missing_legal_basis_ids"])
        self.assertEqual(1, result["report"]["empty_legal_basis_count"])

    def test_delivery_requires_plan_and_rendered_report_to_agree(self) -> None:
        report = (
            "## 四、详细审查意见\n\n### 1. 测试风险\n\n"
            "- 法律依据：《民法典》第五百零九条\n\n## 五、声明\n"
        )
        result = check_delivery_integrity(COLLAPSED_PLAN, report)
        self.assertFalse(result["passed"])
        self.assertIn("R001", result["plan"]["missing_legal_basis_ids"])

    def test_complete_report_passes(self) -> None:
        report = "- 合同名称：测试合同\n- 法律依据：《民法典》第五百零九条\n"
        result = check_report_integrity(report)
        self.assertTrue(result["passed"])
        self.assertEqual([], result["problems"])

    def test_placeholders_within_threshold_pass(self) -> None:
        report = "\n".join(["- 字段：未提及/待补充"] * MAX_MISSING_PLACEHOLDERS)
        self.assertTrue(check_report_integrity(report)["passed"])

    def _run_cli(self, output_name: str, *extra: str) -> tuple[subprocess.CompletedProcess[str], bool, str]:
        with TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "plan.json"
            output_path = Path(tmp) / output_name
            plan_path.write_text(json.dumps(COLLAPSED_PLAN, ensure_ascii=False), encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.report.reporting",
                    "--plan",
                    str(plan_path),
                    "--output",
                    str(output_path),
                    *extra,
                ],
                cwd=SKILL_ROOT,
                capture_output=True,
                text=True,
            )
            return result, output_path.exists(), (
                output_path.read_text(encoding="utf-8") if output_path.exists() else ""
            )

    def test_producer_does_not_self_report_success(self) -> None:
        """渲染无异常不等于成功：字段塌缩时脚本必须非零退出。"""
        result, exists, _ = self._run_cli("out.md")
        self.assertEqual(1, result.returncode)
        self.assertIn("报告未通过完整性复核", result.stderr)
        self.assertFalse(exists, "失败时不得留下可误交付的报告")

    def test_skip_flag_allows_placeholder_draft(self) -> None:
        result, exists, content = self._run_cli(
            "out.md", "--skip-integrity-check", "--draft-authorization", "user-confirmed-20260811"
        )
        self.assertEqual(0, result.returncode)
        self.assertTrue(exists)
        self.assertIn("草稿（已跳过完整性复核）", content)

    def test_skip_flag_requires_recorded_authorization(self) -> None:
        result, exists, _ = self._run_cli("out.md", "--skip-integrity-check")
        self.assertEqual(2, result.returncode)
        self.assertFalse(exists)

    @staticmethod
    def _write_minimal_docx(path: Path) -> None:
        files = {
            "[Content_Types].xml": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Override PartName="/word/document.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                '<Override PartName="/word/settings.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
                "</Types>"
            ),
            "word/_rels/document.xml.rels": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'
            ),
            "word/settings.xml": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>'
            ),
            "word/document.xml": (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>测试合同</w:t></w:r></w:p></w:body></w:document>"
            ),
        }
        with zipfile.ZipFile(path, "w") as archive:
            for relative_path, content in files.items():
                archive.writestr(relative_path, content)

    def test_default_apply_entry_blocks_before_creating_formal_deliverables(self) -> None:
        """默认 DOCX 交付路径必须在写入任何正式产物前阻断塌缩报告。"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            plan_path = root / "plan.json"
            output_docx = root / "revised.docx"
            report_path = root / "report.md"
            report_docx = root / "report.docx"
            log_path = root / "execution.json"
            self._write_minimal_docx(input_docx)
            plan_path.write_text(
                json.dumps({"meta": {"contract_name": "测试合同"}, "summary": {}, "findings": []}, ensure_ascii=False),
                encoding="utf-8",
            )
            config_dir = root / "config"
            config_dir.mkdir()
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.review.apply_review_plan",
                    "--input", str(input_docx),
                    "--plan", str(plan_path),
                    "--output", str(output_docx),
                    "--report", str(report_path),
                    "--report-docx", str(report_docx),
                    "--log", str(log_path),
                    "--author", "测试律师",
                    "--organization", "测试机构",
                    "--party-role", "中立",
                    "--no-archive",
                    "--no-validate",
                ],
                cwd=SKILL_ROOT,
                env=dict(
                    os.environ,
                    CONTRACT_COPILOT_CONFIG_DIR=str(config_dir),
                    CONTRACT_COPILOT_REVIEW_MEMORY=str(config_dir / "review_memory.json"),
                ),
                capture_output=True,
                text=True,
            )
            self.assertEqual(1, result.returncode, result.stderr)
            self.assertIn("报告未通过完整性复核", result.stderr)
            self.assertFalse(output_docx.exists())
            self.assertFalse(report_path.exists())
            self.assertFalse(report_docx.exists())
            self.assertFalse(log_path.exists())


if __name__ == "__main__":
    unittest.main()
