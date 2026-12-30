from __future__ import annotations

import html
import json
import os
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

SKILL_ROOT = Path(__file__).resolve().parents[2]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.report.integrity import check_delivery_integrity  # noqa: E402
from scripts.report.reporting import render_review_report, resolve_delivery  # noqa: E402
from scripts.review.delivery_gate import (  # noqa: E402
    BODY,
    CONTRACT_CATEGORIES,
    FORMAL_ID,
    FORMAL_TITLE,
    INTENSITIES,
    REFERENCE_COMMENT,
    REFERENCE_LIST,
    WITHHELD,
    delivered_plan,
    destination,
    expected_range,
    gate_enabled,
    log_summary,
    plan_fingerprint,
    record_results,
    reference_ids,
    report_items,
    resolve_intensity,
    resolve_reference_mode,
    revised_docx_fingerprint,
    sort_for_delivery,
    word_items,
)

EXPECTED = {"low": 1, "high": 5, "basis": "测试用：篇幅很短的采购合同，预计正文一到五条"}
PREASSESSMENT = {
    "contract_category": "买卖合同",
    "contract_type": "设备采购合同",
    "party_role": "甲方",
    "review_stage": "谈判修订",
    "template_origin": "对方模板",
    "complexity": "低",
    "chars": 300,
    "expected_items": dict(EXPECTED),
}
DEFAULT_CLASS = {
    "text_defect": "must_fix",
    "adverse_term": "material",
    "mechanism_suggestion": "optional",
    "negotiation_ask": "negotiable",
    "formal": "optional",
}
TYPO_FIX = {
    "id": "R007",
    "kind": "formal",
    "risk_level": "P2",
    "issue_class": "optional",
    "title": "“地直”应为“地址”",
    "clause": "第四条",
    "suggestion": "改为“地址”",
    "action": "replace",
    "fact_status": "verified",
    "fact_evidence": "第四条原文为“交货地直”，按同一合同第六条“交货地址”的表述纠正错字。",
    "tag": "w:r",
    "target_text": "地直",
    "replacement_text": "地址",
}


def finding(identifier: str, kind, level="P1", issue_class="auto", **extra) -> dict:
    item = {
        "id": identifier,
        "kind": kind,
        "risk_level": level,
        "title": f"标题{identifier}",
        "clause": "第二条",
        "risk": "说明",
        "suggestion": f"建议{identifier}",
        "legal_basis": "《民法典》第五百零九条",
        "target_text": "第二条",
        "signing_critical": False,
        "signing_critical_reason": "合成例中待核内容不影响签署决定",
    }
    if issue_class == "auto":
        issue_class = DEFAULT_CLASS.get(kind) if isinstance(kind, str) else None
    if issue_class:
        item["issue_class"] = issue_class
    item.update(extra)
    return item


def gated_plan(findings: list, *, intensity: str = "常规", pre: dict | None = None, **meta) -> dict:
    return {
        "review_gate_version": 1,
        "meta": {
            "contract_name": "测试设备采购合同",
            "review_intensity": intensity,
            "preassessment": {**PREASSESSMENT, **(pre or {})},
            **meta,
        },
        "summary": {
            "contract_type": "设备采购合同",
            "parties": {"party_a": "甲公司", "party_b": "乙公司"},
            "overall_risk": "中风险",
            "core_conclusion": "有条件可签",
            "signing_preconditions": ["核对总价和明细并统一合同金额"],
        },
        "findings": findings,
    }


def sort(plan: dict, **options) -> dict:
    options.setdefault("intensity", "常规")
    return sort_for_delivery(plan, plan["findings"], **options)


def section(report: str, heading: str) -> str:
    """The text from a `## ` heading up to the next one."""
    start = report.index(f"## {heading}")
    rest = report[start + len(heading) + 3 :]
    end = rest.find("\n## ")
    return rest[: end if end != -1 else len(rest)]


def docx_fixture(path: Path, extra_files: dict | None = None) -> None:
    paragraphs = (
        "测试设备采购合同",
        "第一条 标的：乙方向甲方提供设备一批。",
        "第二条 合同总价：人民币壹拾万元，明细合计玖万伍仟元。",
        "第三条 乙方应在收到全部货款后发货。",
        "第四条 交货地直：乙方仓库。",
        "第五条 交付地址：________",
        "第六条 签署日期：________",
    )
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/settings.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/>'
            "</Relationships>"
        ),
        "word/_rels/document.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" '
            'Target="settings.xml"/>'
            "</Relationships>"
        ),
        "word/settings.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>'
        ),
        "word/document.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>"
        ),
    }
    files.update(extra_files or {})
    with zipfile.ZipFile(path, "w") as archive:
        for relative_path, content in files.items():
            archive.writestr(relative_path, content)


def docx_parts(path: Path) -> dict:
    """解包后的各个部件；文档里的中文是数字字符引用，先还原再比对。"""
    with zipfile.ZipFile(path) as archive:
        return {name: html.unescape(archive.read(name).decode("utf-8")) for name in archive.namelist() if name.endswith(".xml")}


def comment_anchors(document_xml: str) -> list:
    import re

    return sorted(re.findall(r'<w:commentRangeStart w:id="(\d+)"', document_xml))


def comment_bodies(comments_xml: str) -> list:
    import re

    return sorted(re.findall(r'<w:comment [^>]*w:id="(\d+)"', comments_xml))


def visible_text(document_xml: str) -> str:
    """接受全部修订后能看到的文字：去掉删除的内容，再去掉标签。"""
    import re

    without_deletions = re.sub(r"<w:del\b.*?</w:del>", "", document_xml, flags=re.DOTALL)
    return re.sub(r"<[^>]+>", "", without_deletions)


def without_timestamps(xml: str) -> str:
    """去掉每次运行都会变的属性（时间戳、段落随机编号、修订会话号），剩下的才反映处理结果。"""
    import re

    return re.sub(r'(w:date|w16du:dateUtc|w14:paraId|w14:textId|w:rsid\w*|w16cid:durableId)="[^"]*"', "", xml)


class GateValidationTests(unittest.TestCase):
    def test_gate_key_missing_means_off_and_anything_but_one_is_an_error(self) -> None:
        self.assertFalse(gate_enabled({"meta": {}, "findings": []}))
        for bad in (None, 2, "1", 1.0, True):
            with self.subTest(value=bad):
                with self.assertRaisesRegex(ValueError, "review_gate_version"):
                    gate_enabled({"review_gate_version": bad, "findings": []})

    def test_destination_depends_on_kind_and_intensity_not_on_level(self) -> None:
        self.assertEqual([BODY] * 3, [destination("text_defect", level) for level in INTENSITIES])
        self.assertEqual([BODY] * 3, [destination("adverse_term", level) for level in INTENSITIES])
        self.assertEqual(
            [REFERENCE_LIST, REFERENCE_COMMENT, REFERENCE_COMMENT],
            [destination("mechanism_suggestion", level) for level in INTENSITIES],
        )
        self.assertEqual(
            [WITHHELD, WITHHELD, REFERENCE_COMMENT],
            [destination("negotiation_ask", level) for level in INTENSITIES],
        )
        # 等级不参与决定去向：P2 的不利条款同样进正文
        for level in ("P0", "P1", "P2"):
            self.assertEqual(["R002"], [item["id"] for item in sort(gated_plan([finding("R002", "adverse_term", level)]))["groups"][BODY]])

    def test_substantive_risk_cannot_hide_in_a_suggestion_or_a_material_gap(self) -> None:
        cases = [
            (finding("R003", "mechanism_suggestion", "P0", "must_fix"), "不能承载实质风险"),
            (finding("R003", "mechanism_suggestion", "P2", "must_fix"), "不能承载实质风险"),
            (finding("R003", "negotiation_ask", "P1", "material"), "不能承载实质风险"),
            (finding("R003", "mechanism_suggestion", "P0", "optional"), "P0 / P1 的问题不能只作为备查建议"),
            ({"id": "R004", "kind": "material_gap", "issue_class": "must_fix", "missing": "场地产权证明"}, "不承载实质风险"),
            ({"id": "R004", "kind": "material_gap", "risk_level": "P1", "missing": "场地产权证明"}, "risk_level 应为 P2"),
            (finding("R008", "commercial", "P0", None), "P0 / P1 的问题不能"),
            (finding("R008", "commercial", "P1", "negotiable"), "P0 / P1 的问题不能"),
            (finding("R002", "adverse_term", "P1", "optional"), "归必须处理或实质不利"),
            (finding("R002", "text_defect", "P1", "negotiable"), "归必须处理或实质不利"),
        ]
        for item, message in cases:
            with self.subTest(kind=item.get("kind"), level=item.get("risk_level"), issue_class=item.get("issue_class")):
                with self.assertRaisesRegex(ValueError, message):
                    sort(gated_plan([finding("R001", "text_defect", "P0"), item]))
        # 材料缺口和根据现有文本能看出的保护缺失分别列条：这是留出验证里漏掉场地权利保证的那类情形
        plan = gated_plan(
            [
                finding("R002", "adverse_term", "P1", "material", title="合同没有出租人的权利保证"),
                {"id": "R004", "kind": "material_gap", "missing": "场地产权证明", "check": "出租人对场地是否有权出租"},
            ]
        )
        delivery = sort(plan)
        self.assertEqual(["R002"], [item["id"] for item in delivery["groups"][BODY]])
        self.assertEqual(["R004"], delivery["materials"][0]["source_ids"])

    def test_formal_item_that_blocks_signing_is_a_body_item_not_merged(self) -> None:
        plan = gated_plan([finding("R005", "formal", "P0", "must_fix", title="乙方主体空白", clause="签署页")])
        delivery = sort(plan)
        self.assertEqual(["R005"], [item["id"] for item in delivery["groups"][BODY]])
        self.assertIsNone(delivery["formal"])

    def test_internal_markers_in_the_plan_are_ignored(self) -> None:
        findings = [
            finding("R001", "text_defect", "P0", reference_note=True),
            finding("R002", "mechanism_suggestion", "P2", commented=True),
        ]
        plan = gated_plan(findings)
        delivery = sort(plan)
        self.assertEqual(["R001"], [item["id"] for item in delivery["groups"][BODY]])
        actions = {item["id"]: item.get("action") for item in word_items(delivery)}
        self.assertEqual(("comment", "comment"), (actions["R001"], actions["R002"]))
        for item in word_items(delivery):
            self.assertNotIn("reference_note", item)
            self.assertNotIn("commented", item)
        self.assertEqual({"R002"}, reference_ids(delivery))
        self.assertTrue(findings[0]["reference_note"])        # 计划原件没被改动

    def test_ids_must_be_present_text_unique_and_not_reserved(self) -> None:
        base = finding("R001", "text_defect", "P0")
        cases = [
            ({key: value for key, value in base.items() if key != "id"}, r"findings\[0\]\.id 必须是非空的字符串"),
            (dict(base, id="   "), r"findings\[0\]\.id 必须是非空的字符串"),
            (dict(base, id=3), r"findings\[0\]\.id 必须是非空的字符串"),
            (dict(base, id=["R001"]), r"findings\[0\]\.id 必须是非空的字符串"),
            (dict(base, id="R-FORMAL"), "留给脚本自己生成的条目"),
            (dict(base, id="R-1"), "留给脚本自己生成的条目"),
        ]
        for item, message in cases:
            with self.subTest(item=item.get("id")):
                with self.assertRaisesRegex(ValueError, message):
                    sort(gated_plan([item]))
        with self.assertRaisesRegex(ValueError, "id 重复：R001"):
            sort(gated_plan([base, finding("R001", "adverse_term", "P1")]))

    def test_formal_merge_keeps_every_spot_and_what_to_do_about_it(self) -> None:
        plan = gated_plan(
            [
                finding("R001", "text_defect", "P0"),
                finding("R005", "formal", "P2", title="交付地址空白", clause="第五条", risk="交付地点无法确定", suggestion="签署前补齐交付地址"),
                dict(TYPO_FIX),
            ]
        )
        delivery = sort(plan)
        merged = report_items(delivery)[-1]
        self.assertEqual((FORMAL_ID, "多处"), (merged["id"], merged["clause"]))
        self.assertEqual(["R005", "R007"], merged["source_ids"])
        points = "共 2 处：R005 第五条：交付地址空白（交付地点无法确定）——签署前补齐交付地址；R007 第四条：“地直”应为“地址”——改为“地址”"
        self.assertEqual(points + "（计划在 Word 里直接更正，尚未执行）", merged["risk"])   # 还没执行，不能说已经更正
        # 只有带更正动作的那一处进 Word，按原动作更正、不加批注；其余只列示
        items = word_items(delivery)
        self.assertEqual(["R001", "R007"], [item["id"] for item in items])
        self.assertEqual(("replace", "地址"), (items[1]["action"], items[1]["replacement_text"]))

        # 执行之后按实际结果标注：成功了说已更正，失败了说失败
        record_results(delivery, [{"id": "R001", "status": "applied", "action": "replace"}, {"id": "R007", "status": "applied", "action": "replace"}])
        self.assertEqual(points + "（已在 Word 里直接更正）", report_items(delivery)[-1]["risk"])
        self.assertEqual(["R007"], log_summary(delivery)["formal"]["corrected_in_word"])
        record_results(delivery, [{"id": "R007", "status": "failed", "action": "replace", "message": "原文位置没找到"}])
        self.assertEqual(points + "（更正失败，没有改动 Word，请手工更正，见执行日志）", report_items(delivery)[-1]["risk"])
        self.assertEqual([], log_summary(delivery)["formal"]["corrected_in_word"])

    def test_formal_correction_recognizes_upstream_action_aliases(self) -> None:
        # 独立报告入口拿到的是原始计划（“修订”），批量执行入口拿到的是补全后的计划（replace），两边的认定要一致
        for action in ("修订", "REPLACE", " replace "):
            with self.subTest(action=action):
                delivery = sort(gated_plan([finding("R001", "text_defect", "P0"), dict(TYPO_FIX, action=action)]))
                self.assertEqual(["R007"], delivery["formal_edits"])
                self.assertIn("计划在 Word 里直接更正，尚未执行", delivery["formal"]["risk"])
        listed = sort(gated_plan([finding("R001", "text_defect", "P0"), dict(TYPO_FIX, action="意见书")]))
        self.assertEqual([], listed["formal_edits"])
        self.assertNotIn("更正）", listed["formal"]["risk"])

    def test_formal_item_needs_a_location_a_description_and_an_executable_correction(self) -> None:
        cases = [
            (finding("R005", "formal", "P2", title="交付地址空白", clause=""), "必须写明具体位置"),
            (finding("R005", "formal", "P2", title="", risk="", clause="第五条"), "必须写明具体位置"),
            (dict(TYPO_FIX, target_text=""), "必须用 target_text"),
            ({key: value for key, value in TYPO_FIX.items() if key != "replacement_text"}, "没有 replacement_text"),
            (dict(TYPO_FIX, action="insert", insert_text=""), "没有 insert_text"),
            (dict(TYPO_FIX, action="delete", delete="false"), "delete 不是 true"),
        ]
        for item, message in cases:
            with self.subTest(item=item.get("title")):
                with self.assertRaisesRegex(ValueError, message):
                    sort(gated_plan([item]))

    def test_preassessment_uses_the_upstream_category_and_validates_every_field(self) -> None:
        cases = [
            ({"contract_category": "设备采购"}, "contract_category 必须是"),
            ({"contract_category": None}, "contract_category 必须是"),
            ({"party_role": "待补充"}, "party_role 不能为空"),
            ({"review_stage": "初审"}, "review_stage 必须是"),
            ({"template_origin": "自己写的"}, "template_origin 必须是"),
            ({"complexity": "很高"}, "complexity 必须是"),
            ({"chars": "三千"}, "chars 必须是非负整数"),
            ({"chars": -1}, "chars 必须是非负整数"),
            ({"expected_items": None}, "expected_items"),
            ({"expected_items": {"low": 0, "high": 3}}, "basis 必须是一段文字"),
            ({"expected_items": {"low": 0, "high": 3, "basis": ["估计"]}}, "basis 必须是一段文字"),
            ({"expected_items": {"low": 5, "high": 2, "basis": "测试"}}, "low 不能大于 high"),
            ({"expected_items": {"low": "1", "high": 2, "basis": "测试"}}, "low 必须是非负整数"),
            # 写了预计区间，也不能绕过对 chars 的校验
            ({"chars": "三千", "expected_items": {"low": 0, "high": 3, "basis": "测试"}}, "chars 必须是非负整数"),
        ]
        for pre, message in cases:
            with self.subTest(pre=pre):
                with self.assertRaisesRegex(ValueError, message):
                    sort(gated_plan([finding("R001", "text_defect", "P0")], pre=pre))
        # 上游路由里容易归错的细分类型：由写计划的人按路由给出一级类型，脚本不再按关键词猜
        for category, detail in (
            ("建设工程类合同", "劳务分包合同"),
            ("买卖合同", "商品房买卖合同"),
            ("租赁合同", "国有土地使用权租赁合同"),
            ("知识产权类合同", "技术服务合同"),
        ):
            with self.subTest(category=category):
                delivery = sort(gated_plan([finding("R001", "text_defect", "P0")], pre={"contract_category": category, "contract_type": detail}))
                self.assertEqual(category, delivery["contract_category"])
        self.assertEqual(("买卖合同", "公司投资类合同"), (CONTRACT_CATEGORIES[0], CONTRACT_CATEGORIES[-1]))
        self.assertEqual(12, len(set(CONTRACT_CATEGORIES)))
        with self.assertRaisesRegex(ValueError, "expected_items"):
            expected_range({})
        self.assertEqual(EXPECTED, expected_range({"expected_items": dict(EXPECTED)}))

    def test_bad_field_types_are_reported_not_crashed(self) -> None:
        for kind in (["text_defect"], {"a": 1}, 3, None, "material"):
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValueError, "kind"):
                    sort(gated_plan([finding("R001", kind)]))
        for level in (None, "", [], {"a": 1}, "紧急", "中高", "高低", "较高"):
            with self.subTest(level=level):
                with self.assertRaisesRegex(ValueError, "risk_level"):
                    sort(gated_plan([finding("R001", "text_defect", level)]))
        body = sort(gated_plan([finding("R001", "text_defect", "高"), finding("R002", "text_defect", "中风险")]))["groups"][BODY]
        self.assertEqual(["P0", "P1"], [item["risk_level"] for item in body])
        with self.assertRaisesRegex(ValueError, "issue_class 必须是以下之一"):
            sort(gated_plan([finding("R001", "text_defect", "P0", "important")]))
        with self.assertRaisesRegex(ValueError, "issue_class 必须是以下之一"):
            sort(gated_plan([finding("R001", "text_defect", "P0", None)]))

    def test_few_body_items_need_a_real_recheck_note(self) -> None:
        plan = gated_plan([], pre={"expected_items": {"low": 2, "high": 6, "basis": "测试"}})
        for note in ("", "已核对", {"a": 1}, 123, None):
            plan["meta"]["miss_recheck"] = {"done": True, "note": note}
            with self.subTest(note=note):
                with self.assertRaisesRegex(ValueError, "低于预计区间下限"):
                    sort(plan)
        plan["meta"]["miss_recheck"] = {"done": False, "note": "已逐条核对必查清单和签署前必检项，未发现遗漏"}
        with self.assertRaisesRegex(ValueError, "低于预计区间下限"):
            sort(plan)
        plan["meta"]["miss_recheck"] = {"done": True, "note": "已逐条核对必查清单和签署前必检项，未发现遗漏"}
        delivery = sort(plan)
        self.assertTrue(delivery["signals"]["need_miss_recheck"])
        self.assertFalse(delivery["signals"]["high_density"])

    def test_many_body_items_are_all_kept(self) -> None:
        findings = [finding(f"R{n:03d}", "text_defect") for n in range(1, 13)]
        plan = gated_plan(findings, pre={"expected_items": {"low": 1, "high": 3, "basis": "测试"}})
        delivery = sort(plan)
        self.assertEqual(12, len(delivery["groups"][BODY]))
        self.assertTrue(delivery["signals"]["high_density"])
        self.assertEqual([], delivery["groups"][WITHHELD])

    def test_summary_cannot_contradict_the_body(self) -> None:
        cases = [
            ([finding("R001", "text_defect", "P0")], "低风险", "有条件可签", "低风险"),
            ([finding("R001", "text_defect", "P0", fact_status="verified", fact_evidence="合成测试中已核对原文")], "中风险", "可签", "签署结论"),
            ([finding("R001", "text_defect", "P2")], "高风险", "有条件可签", "高风险"),
        ]
        for findings, overall, conclusion, message in cases:
            with self.subTest(overall=overall, conclusion=conclusion):
                plan = gated_plan(findings)
                plan["summary"].update({"overall_risk": overall, "core_conclusion": conclusion})
                with self.assertRaisesRegex(ValueError, message):
                    sort(plan)
        plan = gated_plan([finding("R001", "text_defect", "P0")])
        plan["summary"].update({"overall_risk": "高风险", "core_conclusion": "不建议签"})
        self.assertEqual(1, len(sort(plan)["groups"][BODY]))

    def test_negative_conclusions_are_not_mistaken_for_an_unconditional_yes(self) -> None:
        # “不可签”里含有“可签”：这是和 P0 一致的否定结论，不能被当成无条件的肯定
        for conclusion in ("不可签", "暂不可签", "不宜签", "暂不宜签署", "不能签"):
            with self.subTest(conclusion=conclusion):
                plan = gated_plan([finding("R001", "text_defect", "P0")])
                plan["summary"].update({"overall_risk": "高风险", "core_conclusion": conclusion})
                self.assertEqual(1, len(sort(plan)["groups"][BODY]))
        plan = gated_plan([finding("R001", "text_defect", "P0")])
        plan["summary"].update({"overall_risk": "高风险", "core_conclusion": "可以签，可签"})
        with self.assertRaisesRegex(ValueError, "签署结论"):
            sort(plan)

    def test_conclusion_cannot_be_unconditional_while_materials_are_missing(self) -> None:
        gap = {"id": "R004", "kind": "material_gap", "missing": "附件二设备清单", "check": "型号与总价是否对应"}
        for conclusion in ("可签", "建议签"):
            with self.subTest(conclusion=conclusion):
                plan = gated_plan([finding("R001", "text_defect", "P2"), gap])
                plan["summary"].update({"overall_risk": "低风险", "core_conclusion": conclusion})
                with self.assertRaisesRegex(ValueError, "待补材料"):
                    sort(plan)
        # 材料不影响实质判断的写有条件可签；关键材料缺失、无法实质判断的沿用上游的“结论待定”
        for conclusion in ("有条件可签", "结论待定——信息补齐前不作签署判断", "不建议签", "暂缓签署，待定"):
            with self.subTest(conclusion=conclusion):
                plan = gated_plan([finding("R001", "text_defect", "P2"), gap])
                plan["summary"].update({"overall_risk": "低风险", "core_conclusion": conclusion})
                self.assertEqual(1, len(sort(plan)["materials"]))
        plan = gated_plan([finding("R001", "text_defect", "P2")])          # 没有待补材料时不受限
        plan["summary"].update({"overall_risk": "低风险", "core_conclusion": "可签"})
        plan["findings"][0]["signing_fact_review"] = {"confirmed": True, "reviewer": "测试律师", "evidence_reference": "测试材料第1项", "gap": plan["findings"][0]["risk"], "reason": "仅影响内部归档，不影响交易条件"}
        self.assertEqual(1, len(sort(plan)["groups"][BODY]))

    def test_signing_requires_a_fixed_conclusion_and_explicit_conditions(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0", fact_status="verified", fact_evidence="合成测试中已核对原文")])
        for conclusion in ("建议直接签署", "有条件可签，但无需满足任何条件", None, []):
            with self.subTest(conclusion=conclusion):
                plan["summary"]["core_conclusion"] = conclusion
                with self.assertRaisesRegex(ValueError, "签署结论"):
                    sort(plan)
        plan["summary"]["core_conclusion"] = "有条件可签"
        plan["summary"]["conclusion"] = "可签"
        with self.assertRaisesRegex(ValueError, "签署结论.*矛盾"):
            sort(plan)
        del plan["summary"]["conclusion"]
        for preconditions in ([], ["待补充"], "签前更正金额"):
            with self.subTest(preconditions=preconditions):
                plan["summary"]["signing_preconditions"] = preconditions
                with self.assertRaisesRegex(ValueError, "signing_preconditions"):
                    sort(plan)
        plan["summary"]["signing_preconditions"] = ["签前更正金额"]
        plan["summary"]["overall_opinion"] = "建议直接签署，不需要满足条件"
        report = render_review_report(plan)
        self.assertIn("- 核心结论：有条件可签", report)
        self.assertIn("- 签署前先决事项：\n  - 签前更正金额", report)
        self.assertNotIn("建议直接签署", report)

    def test_reference_item_never_edits_whatever_flags_it_carries(self) -> None:
        loaded = finding(
            "R003",
            "mechanism_suggestion",
            "P2",
            action="delete",
            delete=True,
            force_edit=True,
            direct_edit=True,
            replacement_text="替换后的整句",
            insert_text="补入的一句",
            recommended_text="推荐措辞",
            edit_type="insert",
            preferred_action="replace",
            suggested_action="delete",
            allow_substantive_rewrite=True,
            allow_placeholder_fill=True,
            remove=True,
        )
        delivery = sort(gated_plan([finding("R001", "text_defect", "P0"), loaded]))
        self.assertEqual({"R003"}, reference_ids(delivery))
        items = {item["id"]: item for item in word_items(delivery)}
        self.assertEqual(("comment", "第二条"), (items["R003"]["action"], items["R003"]["target_text"]))
        for field in ("replacement_text", "recommended_text", "insert_text", "edit_type", "preferred_action", "suggested_action", "delete",
                      "remove", "force_edit", "direct_edit", "allow_substantive_rewrite", "allow_placeholder_fill"):
            self.assertNotIn(field, items["R003"], field)
        self.assertEqual("推荐措辞", delivery["groups"][REFERENCE_COMMENT][0]["recommended_text"])   # 原件留着给意见书用
        self.assertTrue(loaded["force_edit"])                                                      # 计划原件没被改动

    def test_body_items_report_whether_they_actually_reached_word(self) -> None:
        delivery = sort(gated_plan([finding("R001", "text_defect", "P0"), finding("R002", "adverse_term", "P1")]))
        self.assertEqual([None, None], [item["in_word"] for item in log_summary(delivery)["items"]])        # 没执行，不推断
        record_results(
            delivery,
            [{"id": "R001", "status": "applied", "action": "replace"}, {"id": "R002", "status": "report_only", "action": "report-only"}],
        )
        items = {item["id"]: item for item in log_summary(delivery, [{"id": "R001", "status": "applied", "action": "replace"},
                                                                    {"id": "R002", "status": "report_only", "action": "report-only"}])["items"]}
        self.assertEqual(("body", "as_planned"), (items["R001"]["destination"], items["R001"]["in_word"]))
        # 执行器按上游的分流规则把这条改成只进意见书：它还在正文里，但 Word 里没有留痕
        self.assertEqual(("body", "none", "report_only"), (items["R002"]["destination"], items["R002"]["in_word"], items["R002"]["status"]))

    def test_reference_list_can_be_delivered_as_a_list_only(self) -> None:
        plan = gated_plan(
            [finding("R001", "text_defect", "P0"), finding("R003", "mechanism_suggestion", "P2"), finding("R004", "negotiation_ask", "P2")],
            intensity="强势",
        )
        commented = sort(plan, intensity="强势")
        self.assertEqual({"R003", "R004"}, reference_ids(commented))
        listed = sort(plan, intensity="强势", reference_mode="list")
        self.assertEqual(set(), reference_ids(listed))
        self.assertEqual(["R003", "R004"], [item["id"] for item in listed["groups"][REFERENCE_LIST]])
        self.assertEqual(
            ["备查清单设为只列示"] * 2,
            [listed["notes"][item["id"]] for item in listed["groups"][REFERENCE_LIST]],
        )
        self.assertEqual(["R001"], [item["id"] for item in word_items(listed)])
        with self.assertRaisesRegex(ValueError, "备查清单的交付方式必须是"):
            sort(plan, intensity="强势", reference_mode="sometimes")

    def test_shared_resolvers(self) -> None:
        self.assertEqual("克制", resolve_intensity(None, "", "克制"))
        self.assertEqual("强势", resolve_intensity(None, ""))
        with self.assertRaisesRegex(ValueError, "审查口径必须是"):
            resolve_intensity("随便")
        self.assertEqual("list", resolve_reference_mode(None, "list"))
        self.assertEqual("comment", resolve_reference_mode(None))
        with self.assertRaisesRegex(ValueError, "备查清单的交付方式必须是"):
            resolve_reference_mode("all")

    def test_body_is_sorted_by_level_and_the_log_tracks_every_item(self) -> None:
        findings = [
            finding("R010", "text_defect", "P2"),
            finding("R011", "adverse_term", "P0"),
            finding("R012", "adverse_term", "P1"),
            finding("R013", "mechanism_suggestion", "P2", recommended_text="推荐措辞"),
            finding("R014", "negotiation_ask", "P2"),
            {"id": "R015", "kind": "commercial", "risk_level": "P2", "issue_class": "negotiable", "title": "税率口径"},
            {"id": "R016", "kind": "material_gap", "missing": "附件一", "check": "型号"},
            {"id": "R017", "kind": "material_gap", "missing": "附件一"},
            {"id": "R018", "kind": "formal", "risk_level": "P2", "issue_class": "optional", "title": "交付地址空白", "clause": "第五条"},
            dict(TYPO_FIX),
        ]
        plan = gated_plan(findings, pre={"expected_items": {"low": 3, "high": 6, "basis": "测试"}})
        plan["summary"]["overall_risk"] = "高风险"
        delivery = sort(plan)
        self.assertEqual(["R011", "R012", "R010"], [item["id"] for item in delivery["groups"][BODY]])
        results = [
            {"id": "R010", "status": "applied"},
            {"id": "R011", "status": "applied"},
            {"id": "R012", "status": "applied"},
            {"id": "R007", "status": "applied", "action": "replace"},
            {"id": "R013", "status": "report_only", "downgraded": True, "downgrade_reason": "原文位置没找到，改为只列示"},
        ]
        record_results(delivery, results)
        summary = log_summary(delivery, results)
        items = {item["id"]: item for item in summary["items"]}
        self.assertEqual(("body", "as_planned", "applied", None), (items["R011"]["destination"], items["R011"]["in_word"], items["R011"]["status"], items["R011"]["commented"]))
        self.assertEqual(
            ("reference_list", "none", "report_only", False, True, "原文位置没找到，改为只列示"),
            (items["R013"]["destination"], items["R013"]["in_word"], items["R013"]["status"], items["R013"]["commented"], items["R013"]["downgraded"], items["R013"]["downgrade_reason"]),
        )
        self.assertEqual(("withheld", "单边谈判诉求只在强势口径下交付"), (items["R014"]["destination"], items["R014"]["note"]))
        self.assertEqual(("withheld", "商务口径本身不作为问题交付"), (items["R015"]["destination"], items["R015"]["note"]))
        self.assertEqual(["R016", "R017"], summary["materials"][0]["source_ids"])
        self.assertEqual("material_gap", items["R017"]["destination"])
        self.assertEqual(("formal_merged", None), (items["R018"]["destination"], items["R018"]["in_word"]))   # 没有执行记录，不推断
        self.assertEqual(("formal_merged", "correction", "applied"), (items["R007"]["destination"], items["R007"]["in_word"], items["R007"]["status"]))
        self.assertEqual(["R007"], summary["formal"]["corrected_in_word"])
        self.assertEqual(["R018", "R007"], summary["formal"]["source_ids"])
        self.assertEqual(
            {"body": 3, "reference_comment": 0, "reference_list": 1, "withheld": 2, "materials": 1, "formal_merged": 2},
            summary["counts"],
        )


class ReportTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.revised_docx = Path(directory.name) / "revised.docx"
        docx_fixture(self.revised_docx)
        self.revised_digest = revised_docx_fingerprint(self.revised_docx)

    def test_report_puts_only_body_items_in_the_main_sections(self) -> None:
        findings = [
            finding("R001", "text_defect", "P0"),
            finding("R002", "adverse_term", "P1"),
            finding("R003", "mechanism_suggestion", "P2"),
            finding("R004", "commercial", "P2", title="税率口径", suggestion="把税率改为 9%"),
            finding("R005", "formal", "P2", title="交付地址空白", clause="第五条"),
        ]
        plan = gated_plan(findings, pre={"expected_items": {"low": 2, "high": 4, "basis": "测试"}})
        plan["summary"]["key_recommendations"] = ["把税率改为 9%"]
        report = render_review_report(plan)
        detail = section(report, "四、详细审查意见")
        titles = [line[4:].split(". ", 1)[1] for line in detail.splitlines() if line.startswith("### ")]
        self.assertEqual(["标题R001", "标题R002", FORMAL_TITLE], titles)
        highlights = section(report, "三、重要风险提示")
        self.assertIn("标题R001", highlights)
        self.assertIn("标题R002", highlights)
        self.assertNotIn("标题R003", highlights)
        self.assertNotIn("税率口径", report.split("## 附件一")[0])
        self.assertNotIn("把税率改为 9%", report)                # 首页不再照搬 summary 里的推荐
        self.assertIn("  - 建议R001", report)
        self.assertIn("  - 建议R002", report)
        self.assertIn("共 1 处：R005 第五条：交付地址空白", detail)

    def test_first_page_does_not_stop_at_five(self) -> None:
        findings = [finding(f"R{n:03d}", "adverse_term", "P0") for n in range(1, 8)]
        plan = gated_plan(findings, pre={"expected_items": {"low": 1, "high": 9, "basis": "测试"}})
        plan["summary"]["overall_risk"] = "高风险"
        report = render_review_report(plan)
        self.assertEqual(7, section(report, "三、重要风险提示").count("### "))
        self.assertEqual(7, section(report, "二、综合审查意见").count("  - 建议"))

    def test_annex_marks_comment_status_honestly(self) -> None:
        findings = [
            finding("R001", "text_defect", "P0"),
            finding("R002", "mechanism_suggestion", "P2", recommended_text="推荐措辞"),
            finding("R003", "mechanism_suggestion", "P2", target_text=""),
        ]
        plan = gated_plan(findings)
        report = render_review_report(plan)                       # 没有执行日志：计划要批注，但还没有执行
        annex = section(report, "附件一、备查清单")
        self.assertEqual(1, annex.count("- 处理：计划在原文批注，尚未执行"))
        self.assertEqual(1, annex.count("- 处理：仅列示（没有可定位的原文片段，只列示）"))
        self.assertEqual(0, annex.count("- 处理：已在原文批注"))
        self.assertIn("- 建议措辞：推荐措辞", annex)              # 推荐措辞保留给律师，但不作为改文执行
        self.assertIn("仍请委托方过目", annex)                    # 只列示不等于不用看
        self.assertIn("- 备查清单配置：计划逐条在原文批注", report)

        execution = {
            "reviewer_profile": {"author": "测试审查人", "organization": "测试机构"},
            "review_context": {"review_intensity": "常规"},
            "delivery": {
                "plan_fingerprint": plan_fingerprint(plan),
                "revised_docx_sha256": self.revised_digest,
                "reference_mode": "comment",
                "items": [
                    {"id": "R002", "destination": "reference_list", "commented": False, "status": "report_only", "in_word": "none", "action": "comment", "downgrade_reason": "原文位置没找到，改为只列示"},
                    {"id": "R003", "destination": "reference_list", "commented": False},
                ],
            },
        }
        report = render_review_report(plan, execution, revised_docx=self.revised_docx)
        annex = section(report, "附件一、备查清单")
        self.assertEqual(0, annex.count("- 处理：已在原文批注"))
        self.assertEqual(1, annex.count("- 处理：仅列示（原文位置没找到，改为只列示）"))
        execution["delivery"]["items"][0] = {"id": "R002", "destination": "reference_comment", "commented": True, "status": "applied", "in_word": "comment", "action": "comment"}
        report = render_review_report(plan, execution, revised_docx=self.revised_docx)
        annex = section(report, "附件一、备查清单")
        self.assertEqual(1, annex.count("- 处理：已在原文批注"))
        self.assertEqual(0, annex.count("- 处理：尚未执行"))

    def test_incomplete_or_mismatched_log_never_claims_success(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0"),
                           finding("R003", "mechanism_suggestion", "P2"), dict(TYPO_FIX)])
        correct = {"id": "R003", "destination": "reference_comment", "commented": True,
                   "status": "applied", "in_word": "comment", "action": "comment"}
        for digest, records in [
            (plan_fingerprint(plan), []),
            (plan_fingerprint(plan), [dict(correct, status="failed")]),
            (plan_fingerprint(plan), [correct, correct]),
            (plan_fingerprint(plan), [dict(correct, in_word="none")]),
            ("wrong", [correct]),
            (None, [correct]),
        ]:
            with self.subTest(digest=digest, records=records):
                report = render_review_report(plan, {"reviewer_profile": {"author": "测试审查人", "organization": "测试机构"}, "delivery": {
                    "plan_fingerprint": digest, "revised_docx_sha256": self.revised_digest,
                    "items": records}}, revised_docx=self.revised_docx)
                self.assertNotIn("- 处理：已在原文批注", report)
                self.assertIn("执行日志缺少可核验的批注记录", report)
                self.assertIn("执行日志无法核验更正结果", report)

    def test_regeneration_preserves_actual_correction_states(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0"), dict(TYPO_FIX)])
        for status, action, downgraded in [
            ("applied", "replace", False), ("applied", "comment", False),
            ("report_only", "replace", True), ("failed", "replace", False),
            ("report_only", "report-only", False), ("skipped", "skip", False),
        ]:
            with self.subTest(status=status, action=action, downgraded=downgraded):
                delivery = resolve_delivery(plan)
                delivery["plan_fingerprint"] = plan_fingerprint(plan)
                results = [{"id": "R007", "status": status, "action": action, "downgraded": downgraded}]
                record_results(delivery, results)
                recorded = log_summary(delivery, results)
                recorded["revised_docx_sha256"] = self.revised_digest
                regenerated = resolve_delivery(plan, {"delivery": recorded}, revised_docx=self.revised_docx)
                self.assertEqual(delivery["formal"]["risk"], regenerated["formal"]["risk"])

    def test_regeneration_with_a_log_uses_the_intensity_and_mode_that_were_actually_used(self) -> None:
        plan = gated_plan(
            [finding("R001", "text_defect", "P0"), finding("R004", "negotiation_ask", "P2"), finding("R003", "mechanism_suggestion", "P2")],
            intensity="常规",
        )
        without_log = render_review_report(plan)                  # 只有计划：按常规口径，单边谈判诉求不交付
        self.assertNotIn("标题R004", without_log)
        # 批量执行时用了强势口径和只列示：日志记下了实际值，重新生成时照日志来
        execution = {
            "reviewer_profile": {"author": "测试审查人", "organization": "测试机构"},
            "delivery": {
                "plan_fingerprint": plan_fingerprint(plan),
                "revised_docx_sha256": self.revised_digest,
                "intensity": "强势",
                "reference_mode": "list",
                "items": [
                    {"id": "R004", "destination": "reference_list", "commented": False, "status": None, "in_word": None},
                    {"id": "R003", "destination": "reference_list", "commented": False, "status": None, "in_word": None},
                ],
            }
        }
        report = render_review_report(plan, execution, revised_docx=self.revised_docx)
        self.assertIn("- 审查口径：强势", report)
        self.assertIn("- 备查清单配置：仅列示，不在原文批注", report)
        annex = section(report, "附件一、备查清单")
        self.assertIn("### 1. 标题R004", annex)
        self.assertIn("### 2. 标题R003", annex)
        self.assertEqual(2, annex.count("- 处理：仅列示"))
        self.assertNotIn("- 处理：已在原文批注", annex)

    def test_list_mode_is_stated_in_the_report(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0"), finding("R003", "mechanism_suggestion", "P2")])
        report = render_review_report(plan, reference_mode="list")
        self.assertIn("- 备查清单配置：仅列示，不在原文批注", report)
        self.assertIn("- 处理：仅列示（备查清单设为只列示）", report)

    def test_empty_body_with_annexes_says_so(self) -> None:
        plan = gated_plan(
            [finding("R003", "mechanism_suggestion", "P2"), {"id": "R004", "kind": "material_gap", "missing": "附件一设备清单"}],
            pre={"expected_items": {"low": 0, "high": 3, "basis": "测试"}},
        )
        plan["summary"].update({"overall_risk": "低风险", "core_conclusion": "有条件可签"})
        report = render_review_report(plan)
        detail = section(report, "四、详细审查意见")
        self.assertIn("本轮没有需要正式提出的正文审查项", detail)
        self.assertIn("这不等于合同不存在风险", detail)
        self.assertIn("## 附件一、备查清单", report)
        self.assertIn("## 附件二、待补材料", report)

    def test_annexes_are_left_out_when_they_would_be_empty(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0")], pre={"expected_items": {"low": 1, "high": 3, "basis": "测试"}})
        report = render_review_report(plan)
        self.assertNotIn("附件", report)

    def test_integrity_only_looks_at_delivered_items(self) -> None:
        findings = [
            finding("R001", "text_defect", "P0"),
            finding("R002", "commercial", "P2", legal_basis=""),                # 不交付，没有依据也不该拦
            {"id": "R003", "kind": "material_gap", "missing": "附件"},
        ]
        plan = gated_plan(findings, pre={"expected_items": {"low": 1, "high": 3, "basis": "测试"}})
        delivery = resolve_delivery(plan)
        report = render_review_report(plan, delivery=delivery)
        whole = check_delivery_integrity(plan, report)["problems"]
        view = check_delivery_integrity(delivered_plan(plan, delivery), report)["problems"]
        self.assertTrue(any("缺少法律依据" in problem for problem in whole))
        self.assertEqual([], [problem for problem in view if "法律依据" in problem])

    def test_intensity_defaults_like_the_batch_entry_and_rejects_typos(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0")])
        del plan["meta"]["review_intensity"]
        self.assertIn("- 审查口径：强势", render_review_report(plan))        # 与批量执行入口的非交互默认值一致
        plan["meta"]["review_intensity"] = "随便"
        with self.assertRaisesRegex(ValueError, "审查口径必须是"):
            render_review_report(plan)

    def test_invalid_items_block_the_standalone_report_instead_of_being_skipped(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0"), "不是对象"])
        with self.assertRaisesRegex(ValueError, r"findings\[1\] 不是对象"):
            render_review_report(plan)
        # 没启用分拣的旧计划保持原来的宽松处理，不在这次改动范围内
        plan = {"meta": {"review_intensity": "常规"}, "findings": [finding("R001", "unlabelled", "P0", None), "不是对象"]}
        report = render_review_report(plan)
        self.assertIn("### 1. 标题R001", report)
        self.assertNotIn("附件", report)

    def test_materials_section_names_what_to_check_and_stays_after_the_sign_off(self) -> None:
        plan = gated_plan([finding("R001", "text_defect", "P0"), {"id": "R004", "kind": "material_gap", "missing": "附件一设备清单", "check": "型号"}])
        report = render_review_report(plan)
        self.assertIn("- 附件一设备清单（需核对：型号）", section(report, "附件二、待补材料"))
        self.assertNotIn("## 附件一", report)                                  # 没有备查条目就不出空附件
        self.assertLess(report.index("## 六、出具信息"), report.index("## 附件二、待补材料"))


    def test_shipped_example_plan_passes_the_gate(self) -> None:
        with open(SKILL_ROOT / "templates" / "review-plan-gated.example.json", encoding="utf-8") as handle:
            example = json.load(handle)
        delivery = sort_for_delivery(example, example["findings"], intensity=example["meta"]["review_intensity"])
        self.assertEqual(["R001", "R002"], [item["id"] for item in delivery["groups"][BODY]])
        r001 = next(item for item in delivery["groups"][BODY] if item["id"] == "R001")
        self.assertEqual(("comment", "壹拾万元"), (r001["action"], r001["target_text"]))
        self.assertNotIn("replacement_text", r001)
        self.assertEqual("pending", r001["fact_status"])
        self.assertEqual({"R003"}, reference_ids(delivery))
        self.assertEqual(["R005", "R006", "R007"], delivery["formal"]["source_ids"])
        self.assertEqual(["R007"], delivery["formal_edits"])
        self.assertEqual(1, len(delivery["materials"]))
        report = render_review_report(example)
        self.assertIn("## 附件一、备查清单", report)
        self.assertEqual([], check_delivery_integrity(delivered_plan(example, delivery), report)["problems"])

    def test_material_gaps_with_the_same_missing_merge_checks_in_order(self) -> None:
        plan = gated_plan(
            [
                finding("R001", "text_defect", "P0"),
                {"id": "R004", "kind": "material_gap", "missing": "附件一设备清单", "check": "型号、数量与总价是否对应"},
                {"id": "R009", "kind": "material_gap", "missing": "附件一设备清单", "check": "核对附件版本和签署页"},
            ]
        )
        delivery = sort(plan)
        self.assertEqual(1, len(delivery["materials"]))
        entry = delivery["materials"][0]
        self.assertEqual(["R004", "R009"], entry["source_ids"])
        self.assertEqual(["型号、数量与总价是否对应", "核对附件版本和签署页"], entry["checks"])
        self.assertEqual("型号、数量与总价是否对应；核对附件版本和签署页", entry["check"])
        report = render_review_report(plan)
        self.assertIn(
            "附件一设备清单（需核对：型号、数量与总价是否对应；核对附件版本和签署页）",
            section(report, "附件二、待补材料"),
        )
        summary = log_summary(delivery)
        self.assertEqual(["R004", "R009"], summary["materials"][0]["source_ids"])
        self.assertEqual(["型号、数量与总价是否对应", "核对附件版本和签署页"], summary["materials"][0]["checks"])

    def test_unverified_body_edits_do_not_reach_the_word_action_list(self) -> None:
        for action in ("修订", "insert", "delete", "auto", None):
            with self.subTest(action=action):
                item = finding("R001", "text_defect", "P0", action=action, force_edit=True,
                               replacement_text="柒万元", insert_text="柒万元", delete=True)
                if action is None:
                    item.pop("action")  # 缺省动作；显式 null 是无效动作
                items = word_items(sort(gated_plan([item])))
                self.assertEqual("comment", items[0]["action"])
                for key in ("force_edit", "replacement_text", "insert_text", "delete"):
                    self.assertNotIn(key, items[0])
                self.assertEqual("柒万元", item["replacement_text"])

    def test_pending_body_edit_without_an_anchor_stays_report_only(self) -> None:
        item = finding("R001", "text_defect", "P0", action="replace", target_text=None, evidence_quote="金额相互矛盾",
                       fact_status="pending", replacement_text="柒万元")
        delivery = sort(gated_plan([item]))
        self.assertEqual("report-only", word_items(delivery)[0]["action"])
        self.assertNotIn("replacement_text", report_items(delivery)[0])

    def test_verified_status_requires_a_source(self) -> None:
        for status, evidence in (("verified", "待补"), ("pending_review", "签署版附件一")):
            with self.subTest(status=status):
                item = finding("R001", "text_defect", "P0", action="replace", replacement_text="柒万元",
                               fact_status=status, fact_evidence=evidence)
                with self.assertRaisesRegex(ValueError, "R001.*fact_(status|evidence)"):
                    sort(gated_plan([item]))

    def test_pending_formal_correction_remains_in_the_report(self) -> None:
        item = dict(TYPO_FIX, fact_status="pending", force_edit=True)
        delivery = sort(gated_plan([item], pre={"expected_items": dict(EXPECTED, low=0)}))
        self.assertEqual([], word_items(delivery))
        self.assertEqual([], delivery["formal_edits"])
        self.assertIn("事实尚未核验", delivery["formal"]["risk"])

    def test_identical_material_gap_checks_are_listed_once(self) -> None:
        plan = gated_plan(
            [
                finding("R001", "text_defect", "P0"),
                {"id": "R004", "kind": "material_gap", "missing": "附件一设备清单", "check": "型号"},
                {"id": "R009", "kind": "material_gap", "missing": "附件一设备清单", "check": "型号"},
            ]
        )
        delivery = sort(plan)
        self.assertEqual(["R004", "R009"], delivery["materials"][0]["source_ids"])
        self.assertEqual(["型号"], delivery["materials"][0]["checks"])
        self.assertEqual("型号", delivery["materials"][0]["check"])


GATED_PLAN = {
    "review_gate_version": 1,
    "meta": {
        "contract_name": "测试设备采购合同",
        "client_name": "甲公司",
        "party_role": "甲方",
        "review_intensity": "常规",
        "preassessment": {
            "contract_category": "买卖合同",
            "contract_type": "设备采购合同",
            "party_role": "甲方",
            "review_stage": "谈判修订",
            "template_origin": "对方模板",
            "complexity": "低",
            "chars": 300,
            "expected_items": {"low": 1, "high": 4, "basis": "测试用：篇幅很短的采购合同，预计正文一到四条"},
        },
    },
    "summary": {
        "contract_type": "设备采购合同",
        "parties": {"party_a": "甲公司", "party_b": "乙公司"},
        "overall_risk": "中风险",
        "core_conclusion": "有条件可签",
        "signing_preconditions": ["统一合同金额", "补齐并核对设备清单"],
        "key_recommendations": ["把税率改为 9%"],
    },
    "findings": [
        {
            "id": "R001",
            "kind": "text_defect",
            "issue_class": "must_fix",
            "risk_level": "P0",
            "title": "合同总价与明细合计不一致",
            "clause": "第二条",
            "risk": "总价与大写金额不一致",
            "suggestion": "核对后统一",
            "legal_basis": "《民法典》第四百七十条",
            "action": "replace",
            "fact_status": "verified",
            "fact_evidence": "双方签署的价格确认单第二项确认合同总价为玖万伍仟元。",
            "tag": "w:r",
            "target_text": "壹拾万元",
            "replacement_text": "玖万伍仟元",
        },
        {
            "id": "R002",
            "kind": "adverse_term",
            "issue_class": "material",
            "risk_level": "P1",
            "signing_critical": False,
            "signing_critical_reason": "合成例中待核内容不影响签署决定",
            "title": "全额预付后没有交付保障",
            "clause": "第三条",
            "risk": "付款后对方不发货时缺乏制约",
            "suggestion": "增加解除和限期退款安排",
            "legal_basis": "《民法典》第五百六十三条",
            "action": "comment",
            "target_text": "收到全部货款后发货",
        },
        {
            "id": "R003",
            "kind": "mechanism_suggestion",
            "issue_class": "optional",
            "risk_level": "P2",
            "title": "建议补充逾期交货违约金",
            "clause": "第三条",
            "risk": "没有约定逾期交货的责任",
            "suggestion": "按日万分之五计违约金",
            "legal_basis": "《民法典》第五百八十五条",
            "action": "insert",
            "target_text": "收到全部货款后发货",
            "insert_text": "甲方有权要求乙方按日支付违约金。",
            "recommended_text": "乙方逾期交货的，每逾期一日按合同总价的万分之五向甲方支付违约金。",
            "force_edit": True,
        },
        {"id": "R004", "kind": "material_gap", "risk_level": "P2", "title": "设备清单未提供", "missing": "附件一设备清单", "check": "型号、数量与总价是否对应"},
        {"id": "R005", "kind": "formal", "issue_class": "optional", "risk_level": "P2", "title": "交付地址空白", "clause": "第五条", "risk": "交付地址留空"},
        {"id": "R006", "kind": "formal", "issue_class": "optional", "risk_level": "P2", "title": "签署日期空白", "clause": "第六条", "risk": "签署日期留空"},
        dict(TYPO_FIX, legal_basis=""),
        {"id": "R008", "kind": "commercial", "issue_class": "negotiable", "risk_level": "P2", "title": "税率口径", "clause": "第二条", "risk": "适用 13% 税率", "suggestion": "改为 9%"},
    ],
}


class DeliveryGateEndToEndTests(unittest.TestCase):
    def _run(self, root: Path, plan: dict, *extra: str, validate: bool = False, extra_files: dict | None = None,
             with_context: bool = True) -> subprocess.CompletedProcess:
        input_docx = root / "input.docx"
        plan_path = root / "plan.json"
        docx_fixture(input_docx, extra_files)
        plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        env = dict(
            os.environ,
            CONTRACT_COPILOT_CONFIG_DIR=str(root / "config"),
            CONTRACT_COPILOT_REVIEW_MEMORY=str(root / "config" / "review_memory.json"),
        )
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.review.apply_review_plan",
                "--input", str(input_docx),
                "--plan", str(plan_path),
                "--output", str(root / "revised.docx"),
                "--report", str(root / "report.md"),
                "--report-docx", str(root / "report.docx"),
                "--log", str(root / "execution.json"),
                "--author", "测试律师",
                "--organization", "测试机构",
                *(["--client-name", "甲公司", "--party-role", "甲方", "--review-intensity", "常规"] if with_context else []),
                "--no-archive",
                *([] if validate else ["--no-validate"]),
                *extra,
            ],
            cwd=SKILL_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def _report(self, root: Path, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.report.reporting",
                "--plan", str(root / "plan.json"),
                "--output", str(root / "report-standalone.md"),
                *extra,
            ],
            cwd=SKILL_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    @staticmethod
    def _load(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    def test_gated_run_delivers_two_word_files(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, GATED_PLAN)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertTrue((root / "revised.docx").exists())
            self.assertTrue((root / "report.docx").exists())
            report = (root / "report.md").read_text(encoding="utf-8")
            log = self._load(root / "execution.json")
            parts = docx_parts(root / "revised.docx")

            self.assertEqual(["0", "1", "2"], comment_anchors(parts["word/document.xml"]))
            self.assertEqual(["0", "1", "2"], comment_bodies(parts["word/comments.xml"]))
            self.assertEqual(3, parts["word/document.xml"].count("<w:commentRangeEnd"))
            self.assertEqual(3, parts["word/document.xml"].count("<w:commentReference"))
            comments = parts["word/comments.xml"]
            self.assertIn("备查建议，供参考", comments)                       # 备查条目：只批注
            self.assertIn("【建议措辞】乙方逾期交货的", comments)              # 推荐措辞保留在批注文字里
            self.assertNotIn("甲方有权要求乙方按日支付违约金。", parts["word/document.xml"])   # 它的改文没有落进正文
            self.assertNotIn("交付地址留空", comments)                         # 只列示的形式问题不加批注
            self.assertNotIn("地直", comments)
            # 能直接更正的文字错误仍在 Word 里改掉了（执行器按最小差异只改“直”→“址”）
            self.assertIn("<w:delText>直</w:delText>", parts["word/document.xml"])
            self.assertIn("<w:t>址</w:t>", parts["word/document.xml"])
            from xml.etree import ElementTree

            namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            document = ElementTree.fromstring(parts["word/document.xml"])
            paragraphs = [
                "".join(text.text or "" for text in paragraph.iter(namespace + "t"))
                for paragraph in document.iter(namespace + "p")
            ]
            self.assertIn("第四条 交货地址：乙方仓库。", paragraphs)
            self.assertNotIn("税率口径", report)
            self.assertIn("## 附件一、备查清单", report)
            self.assertIn("- 处理：已在原文批注", report)
            self.assertIn("## 附件二、待补材料", report)
            self.assertIn("R007 第四条：“地直”应为“地址”——改为“地址”（已在 Word 里直接更正）", report)

            counts = log["delivery"]["counts"]
            self.assertEqual(
                {"body": 2, "reference_comment": 1, "reference_list": 0, "withheld": 1, "materials": 1, "formal_merged": 3},
                counts,
            )
            statuses = {item["id"]: item["status"] for item in log["results"]}
            self.assertEqual({"R001": "applied", "R002": "applied", "R003": "applied", "R007": "applied"}, statuses)
            logged = {item["id"]: item for item in log["delivery"]["items"]}
            self.assertEqual(("reference_comment", "comment", True), (logged["R003"]["destination"], logged["R003"]["in_word"], logged["R003"]["commented"]))
            self.assertEqual(("formal_merged", "correction"), (logged["R007"]["destination"], logged["R007"]["in_word"]))
            self.assertEqual(["R007"], log["delivery"]["formal"]["corrected_in_word"])
            self.assertEqual(
                "交付分拣: 正文=2，备查=1（其中批注=1），待补材料=1，形式问题合并=3，未交付=1",
                [line for line in result.stdout.splitlines() if line.startswith("交付分拣")][0],
            )

    def test_gated_run_with_default_validation(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, GATED_PLAN, validate=True)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertTrue((root / "revised.docx").exists())

    def test_shipped_example_comments_on_unverified_amount_and_keeps_gap_visible(self) -> None:
        with open(SKILL_ROOT / "templates" / "review-plan-gated.example.json", encoding="utf-8") as handle:
            example = json.load(handle)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, example, validate=True)
            self.assertEqual(0, result.returncode, result.stderr)
            parts = docx_parts(root / "revised.docx")
            text = visible_text(parts["word/document.xml"])
            self.assertIn("第二条 合同总价：人民币壹拾万元，明细合计玖万伍仟元。", text)
            self.assertNotIn("合同总价：人民币玖万伍仟元", text)
            self.assertNotIn("<w:delText>壹拾万元</w:delText>", parts["word/document.xml"])
            self.assertIn("核对后统一", parts["word/comments.xml"])
            report = (root / "report.md").read_text(encoding="utf-8")
            self.assertIn("### 1. 合同总价与明细合计不一致", report)
            self.assertIn("合同总价写为壹拾万元，明细合计为玖万伍仟元，正确总价尚待核实", report)
            self.assertIn("附件一设备清单（需核对：型号、数量与总价是否对应）", report)
            log = self._load(root / "execution.json")
            logged = {item["id"]: item for item in log["delivery"]["items"]}
            self.assertEqual(("comment", "applied"), (logged["R001"]["action"], logged["R001"]["status"]))
            self.assertEqual("material_gap", logged["R004"]["destination"])
            self.assertEqual(["R004"], log["delivery"]["materials"][0]["source_ids"])

    def test_amount_replacement_requires_verified_facts(self) -> None:
        example = json.loads((SKILL_ROOT / "templates" / "review-plan-gated.example.json").read_text(encoding="utf-8"))
        for verified in (False, True):
            with self.subTest(verified=verified), TemporaryDirectory() as tmp:
                plan = json.loads(json.dumps(example))
                amount = plan["findings"][0]
                amount.update(action="replace", tag="w:r", replacement_text="玖万伍仟元", force_edit=True)
                if verified:
                    plan["findings"] = [item for item in plan["findings"] if item["id"] != "R004"]
                    plan["summary"]["signing_preconditions"].pop(0)
                    amount.update(fact_status="verified", fact_evidence="已签署的附件一设备清单末行确认总价为玖万伍仟元。", force_edit=False,
                                  risk="合同总价与已签署的清单不一致", suggestion="按已签署的清单更正总价")
                action = "replace" if verified else "comment"
                self.assertEqual(action, word_items(sort(plan))[0]["action"])
                root = Path(tmp)
                result = self._run(root, plan, validate=True)
                self.assertEqual(0, result.returncode, result.stderr)
                parts = docx_parts(root / "revised.docx")
                text = "".join(visible_text(parts["word/document.xml"]).split())
                expected = "玖万伍仟元" if verified else "壹拾万元"
                self.assertIn(f"合同总价：人民币{expected}，明细合计玖万伍仟元。", text)
                log = self._load(root / "execution.json")
                logged = next(item for item in log["delivery"]["items"] if item["id"] == "R001")
                self.assertEqual((action, "applied"), (logged["action"], logged["status"]))
                if not verified:
                    self.assertIn("核对后统一", parts["word/comments.xml"])
                    self.assertIn("事实尚未核验", logged["note"])
                    self.assertIn("附件一设备清单", (root / "report.md").read_text(encoding="utf-8"))

    def test_reference_list_can_be_listed_only_at_run_time(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, GATED_PLAN, "--reference-mode", "list")
            self.assertEqual(0, result.returncode, result.stderr)
            parts = docx_parts(root / "revised.docx")
            self.assertEqual(["0", "1"], comment_anchors(parts["word/document.xml"]))      # 正文两条；备查条目不批注
            self.assertNotIn("备查建议", parts["word/comments.xml"])
            report = (root / "report.md").read_text(encoding="utf-8")
            self.assertIn("- 备查清单配置：仅列示，不在原文批注", report)
            self.assertIn("- 处理：仅列示（备查清单设为只列示）", report)
            counts = self._load(root / "execution.json")["delivery"]["counts"]
            self.assertEqual((0, 1), (counts["reference_comment"], counts["reference_list"]))

    def test_reference_item_without_anchor_is_downgraded_to_list_only(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"][2]["target_text"] = "原文里没有的一句话"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan)
            self.assertEqual(0, result.returncode, result.stderr)
            log = self._load(root / "execution.json")
            result_by_id = {item["id"]: item for item in log["results"]}
            self.assertEqual("report_only", result_by_id["R003"]["status"])
            self.assertTrue(result_by_id["R003"]["downgraded"])
            self.assertEqual(0, log["failed"])
            self.assertEqual(1, log["delivery"]["counts"]["reference_list"])
            report = (root / "report.md").read_text(encoding="utf-8")
            self.assertIn("- 处理：仅列示（原文位置没找到，改为只列示）", report)
            parts = docx_parts(root / "revised.docx")
            self.assertEqual(comment_bodies(parts["word/comments.xml"]), comment_anchors(parts["word/document.xml"]))

    def test_comment_write_failure_is_rolled_back_and_reported_as_failure(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"] = [plan["findings"][2]]                                   # 只留备查条目 R003
        plan["meta"]["preassessment"]["expected_items"] = {"low": 0, "high": 3, "basis": "测试"}
        plan["summary"]["overall_risk"] = "低风险"
        broken = {"word/comments.xml": '<?xml version="1.0" encoding="UTF-8"?><comments xmlns="urn:example"/>'}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan, extra_files=broken)
            self.assertEqual(1, result.returncode, result.stderr)                  # 不算安全降级
            self.assertIn("失败=1", result.stdout)
            log = self._load(root / "execution.json")
            self.assertEqual("failed", log["results"][0]["status"])
            self.assertIn("写入失败", log["results"][0]["message"])
            self.assertIn("已撤回这一条批注的全部改动", log["results"][0]["message"])
            self.assertEqual(1, log["delivery"]["counts"]["reference_list"])
            self.assertEqual(("reference_list", "none"), (log["delivery"]["items"][0]["destination"], log["delivery"]["items"][0]["in_word"]))
            self.assertIn("批注写入失败", log["delivery"]["items"][0]["note"])
            parts = docx_parts(root / "revised.docx")
            self.assertEqual([], comment_anchors(parts["word/document.xml"]))      # 没有留下空锚点
            self.assertEqual(0, parts["word/document.xml"].count("commentReference"))
            report = (root / "report.md").read_text(encoding="utf-8")
            self.assertIn("仅列示（批注写入失败，已回滚，未在原文批注（见执行日志））", report)

    def test_body_item_without_legal_basis_blocks_delivery_but_a_reference_item_does_not(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"][0]["legal_basis"] = ""                # 正文条目没有法律依据
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan)
            self.assertEqual(1, result.returncode, result.stderr)
            self.assertIn("法律依据", result.stderr)
            for name in ("revised.docx", "report.md", "report.docx"):
                self.assertFalse((root / name).exists(), name)
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"][2]["legal_basis"] = ""                # 备查条目没有法律依据：不因此拦下整份交付
        plan["findings"][7]["legal_basis"] = ""                # 不交付的商务口径同上
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan, validate=True)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertTrue((root / "revised.docx").exists())

    def test_unlocated_formal_correction_is_labelled_and_is_not_a_failure(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"][6]["target_text"] = "原文里没有的词"          # R007 的更正定位不到
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan)
            self.assertEqual(0, result.returncode, result.stderr)      # 定位失败时文档还没动：不算失败项
            log = self._load(root / "execution.json")
            statuses = {item["id"]: item for item in log["results"]}
            self.assertEqual(("report_only", True), (statuses["R007"]["status"], statuses["R007"]["downgraded"]))
            self.assertEqual(0, log["failed"])
            self.assertEqual([], log["delivery"]["formal"]["corrected_in_word"])
            self.assertEqual({"R007": "missed"}, log["delivery"]["formal"]["corrections"])
            item = {item["id"]: item for item in log["delivery"]["items"]}["R007"]
            self.assertEqual(("formal_merged", "none", "report_only"), (item["destination"], item["in_word"], item["status"]))
            report = (root / "report.md").read_text(encoding="utf-8")
            self.assertIn("改为“地址”（没有在 Word 里定位到原文，未更正，请手工更正）", report)
            self.assertNotIn("已在 Word 里直接更正", report)
            self.assertIn("- 处理：已在原文批注", report)               # 其余条目照常交付
            xml = docx_parts(root / "revised.docx")["word/document.xml"]
            self.assertEqual(1, xml.count("第四条 交货地直：乙方仓库。"))          # 这一处原样保留，没有被改

    def test_formal_correction_that_fails_while_editing_is_a_failure(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        # 再加一处更正，落在已经被 R007 改过的段落里：执行器不改写带修订痕迹的段落
        plan["findings"].insert(7, {"id": "R009", "kind": "formal", "risk_level": "P2", "issue_class": "optional", "title": "仓库名称写错",
                                    "clause": "第四条", "suggestion": "改为“乙方存货仓”", "action": "replace", "tag": "w:p",
                                    "target_text": "乙方仓库", "replacement_text": "乙方存货仓",
                                    "fact_status": "verified", "fact_evidence": "双方盖章的仓库清单载明乙方存货仓。"})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan)
            self.assertEqual(1, result.returncode, result.stderr)      # 写入阶段的失败不能当作安全降级
            log = self._load(root / "execution.json")
            statuses = {item["id"]: item for item in log["results"]}
            self.assertEqual("failed", statuses["R009"]["status"])
            self.assertIn("tracked changes", statuses["R009"]["message"])
            self.assertEqual("applied", statuses["R007"]["status"])
            self.assertEqual(["R007"], log["delivery"]["formal"]["corrected_in_word"])
            self.assertEqual({"R007": "applied", "R009": "failed"}, log["delivery"]["formal"]["corrections"])
            report = (root / "report.md").read_text(encoding="utf-8")
            self.assertIn("改为“地址”（已在 Word 里直接更正）", report)
            self.assertIn("改为“乙方存货仓”（更正失败，没有改动 Word，请手工更正，见执行日志）", report)

    def test_edit_and_following_comment_failure_roll_back_together(self) -> None:
        # 分别覆盖替换、插入、删除后写批注失败；此前成功的其他条目必须保留。
        for action, payload in [
            ("replace", {"replacement_text": "地址"}),
            ("insert", {"insert_text": "补充文字"}),
            ("delete", {"delete": True}),
        ]:
            with self.subTest(action=action), TemporaryDirectory() as tmp:
                root = Path(tmp)
                plan = json.loads(json.dumps(GATED_PLAN))
                item = plan["findings"][6]
                item.pop("replacement_text", None)
                item.update(payload, action=action, force_edit=True, comment="无效批注\x01")
                result = self._run(root, plan, validate=True)
                self.assertEqual(1, result.returncode, result.stderr)
                log = self._load(root / "execution.json")
                self.assertEqual("failed", {r["id"]: r for r in log["results"]}["R007"]["status"])
                self.assertEqual("failed", log["delivery"]["formal"]["corrections"]["R007"])
                parts = docx_parts(root / "revised.docx")
                self.assertIn("第四条 交货地直：乙方仓库。", parts["word/document.xml"])
                self.assertEqual(["0", "1", "2"], comment_anchors(parts["word/document.xml"]))
                report = (root / "report.md").read_text(encoding="utf-8")
                self.assertIn("更正失败，没有改动 Word", report)
                self.assertIn("更正失败，没有改动 Word", render_review_report(plan, log, revised_docx=root / "revised.docx"))

    def test_both_entrypoints_reject_ambiguous_or_invalid_arrays(self) -> None:
        for arrays in ({"findings": [], "risks": [dict(TYPO_FIX)]},
                       {"findings": None}, {"risks": {}}, {}):
            with self.subTest(arrays=arrays), TemporaryDirectory() as tmp:
                root = Path(tmp)
                plan = json.loads(json.dumps(GATED_PLAN))
                plan.pop("findings")
                plan.update(arrays)
                batch = self._run(root, plan)
                self.assertEqual(2, batch.returncode, batch.stderr)
                report = self._report(root)
                self.assertEqual(2, report.returncode, report.stderr)
                for name in ("revised.docx", "report.md", "report-standalone.md", "execution.json"):
                    self.assertFalse((root / name).exists())

    def test_both_entrypoints_accept_risks_alias(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = json.loads(json.dumps(GATED_PLAN))
            plan["risks"] = plan.pop("findings")
            batch = self._run(root, plan, validate=True)
            self.assertEqual(0, batch.returncode, batch.stderr)
            report = self._report(root, "--execution", str(root / "execution.json"),
                                  "--revised-docx", str(root / "revised.docx"))
            self.assertEqual(0, report.returncode, report.stderr)
            self.assertIn("已在 Word 里直接更正", (root / "report-standalone.md").read_text(encoding="utf-8"))

    def test_gate_rejection_leaves_no_outputs_and_explains_itself(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"] = [item for item in plan["findings"] if item["id"] not in {"R001", "R002"}]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan)
            self.assertEqual(2, result.returncode)
            self.assertIn("交付分拣未通过，没有生成交付物", result.stderr)
            self.assertIn("正文只有 0 条，低于预计区间下限 1 条", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            for name in ("revised.docx", "report.md", "report.docx", "execution.json"):
                self.assertFalse((root / name).exists(), name)

            plan["meta"]["miss_recheck"] = {"done": True, "note": "已逐条核对必查清单和签署前必检项，未发现遗漏"}
            result = self._run(root, plan)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn("漏报复核: 正文条数低于预计区间下限", result.stdout)

    def test_rejections_that_used_to_be_silent(self) -> None:
        base = json.loads(json.dumps(GATED_PLAN))
        cases = [
            ("null 版本号", lambda p: p.update({"review_gate_version": None}), "review_gate_version"),
            ("重复 id", lambda p: p["findings"].append(dict(p["findings"][1])), "id 重复"),
            ("必须处理的机制建议", lambda p: p["findings"][2].update({"issue_class": "must_fix", "risk_level": "P0"}), "不能承载实质风险"),
            ("带实质风险的材料缺口", lambda p: p["findings"][3].update({"issue_class": "must_fix"}), "不承载实质风险"),
            ("总体风险与正文矛盾", lambda p: p["summary"].update({"overall_risk": "低风险"}), "低风险"),
            ("没有预计区间", lambda p: p["meta"]["preassessment"].pop("expected_items"), "expected_items"),
            ("一级类型不在 12 类里", lambda p: p["meta"]["preassessment"].update({"contract_category": "采购"}), "contract_category"),
        ]
        for name, mutate, message in cases:
            with self.subTest(case=name):
                plan = json.loads(json.dumps(base))
                mutate(plan)
                with TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    result = self._run(root, plan)
                    self.assertEqual(2, result.returncode, result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertFalse((root / "revised.docx").exists())

    def test_plan_without_the_key_runs_as_before(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        del plan["review_gate_version"]
        del plan["meta"]["preassessment"]
        plan["findings"] = [item for item in plan["findings"] if item["id"] in {"R001", "R002", "R003"}]
        for key in ("force_edit", "recommended_text", "issue_class", "kind"):       # 旧计划里没有这些字段
            plan["findings"][2].pop(key, None)
        for item in plan["findings"][:2]:
            item.pop("issue_class", None)
            item.pop("kind", None)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self._run(root, plan)
            self.assertEqual(0, result.returncode, result.stderr)
            log = self._load(root / "execution.json")
            self.assertNotIn("delivery", log)
            self.assertNotIn("交付分拣", result.stdout)
            report = (root / "report.md").read_text(encoding="utf-8")
            self.assertNotIn("附件", report)
            self.assertNotIn("备查清单：", report)
            self.assertEqual(3, section(report, "四、详细审查意见").count("### "))   # 旧流程：每一条都进意见书正文
            self.assertIn("建议补充逾期交货违约金", section(report, "四、详细审查意见"))
            # 旧流程的自动分流原样生效：这条 P2 的优化建议按上游既有规则只进意见书
            self.assertEqual(
                [("R001", "applied"), ("R002", "applied"), ("R003", "report_only")],
                [(item["id"], item["status"]) for item in log["results"]],
            )

    def test_internal_marker_in_an_ungated_plan_changes_nothing(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        del plan["review_gate_version"]
        del plan["meta"]["preassessment"]
        plan["findings"] = [item for item in plan["findings"] if item["id"] in {"R001", "R002", "R003"}]
        for key in ("force_edit", "recommended_text", "issue_class", "kind"):
            plan["findings"][2].pop(key, None)
        marked = json.loads(json.dumps(plan))
        marked["findings"][1]["reference_note"] = True
        marked["findings"][0]["commented"] = True
        marked["findings"][2]["downgraded"] = True
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plain = self._run(root, plan)
            self.assertEqual(0, plain.returncode, plain.stderr)
            plain_log = self._load(root / "execution.json")
            plain_comments = docx_parts(root / "revised.docx")["word/comments.xml"]
            other = root / "other"
            other.mkdir()
            marked_result = self._run(other, marked)
            self.assertEqual(0, marked_result.returncode, marked_result.stderr)
            marked_log = self._load(other / "execution.json")
            self.assertEqual(
                [(item["id"], item["status"], item["action"]) for item in plain_log["results"]],
                [(item["id"], item["status"], item["action"]) for item in marked_log["results"]],
            )
            self.assertEqual(without_timestamps(plain_comments), without_timestamps(docx_parts(other / "revised.docx")["word/comments.xml"]))
            self.assertNotIn("备查建议", plain_comments)

    def test_standalone_report_marks_planned_comments_as_not_executed_until_a_log_says_otherwise(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"][2]["target_text"] = "原文里没有的一句话"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            first = self._report(root)
            self.assertEqual(0, first.returncode, first.stderr)
            report = (root / "report-standalone.md").read_text(encoding="utf-8")
            self.assertNotIn("- 处理：已在原文批注", report)                      # 还没执行，不能说已经批注
            self.assertIn("- 处理：计划在原文批注，尚未执行", report)
            self.assertIn("（计划在 Word 里直接更正，尚未执行）", report)        # 形式问题的更正同理
            self.assertNotIn("已在 Word 里直接更正", report)

            batch_dir = root / "batch"
            batch_dir.mkdir()
            batch = self._run(batch_dir, plan)
            self.assertEqual(0, batch.returncode, batch.stderr)
            # 独立入口读的是同一份计划，执行日志来自批量入口
            rerun = self._report(root, "--execution", str(batch_dir / "execution.json"),
                                 "--revised-docx", str(batch_dir / "revised.docx"))
            self.assertEqual(0, rerun.returncode, rerun.stderr)
            report = (root / "report-standalone.md").read_text(encoding="utf-8")
            self.assertIn("- 处理：仅列示（原文位置没找到，改为只列示）", report)
            self.assertIn("（已在 Word 里直接更正）", report)                    # 日志说这一处改成了，才说改成了

    def test_standalone_report_rejects_a_bad_plan_and_writes_nothing(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"].append("不是对象")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            result = self._report(root)
            self.assertEqual(2, result.returncode)
            self.assertIn("交付分拣未通过，没有生成报告", result.stderr)
            self.assertFalse((root / "report-standalone.md").exists())

    def test_gated_identity_cannot_be_overridden_at_execution(self) -> None:
        cases = [
            (("--party-role", "乙方", "--client-name", "乙公司"), "审查立场"),
            (("--client-name", "乙公司"), "委托方"),
        ]
        for arguments, message in cases:
            with self.subTest(arguments=arguments), TemporaryDirectory() as tmp:
                root = Path(tmp)
                result = self._run(root, GATED_PLAN, *arguments)
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertFalse((root / "revised.docx").exists())
                self.assertFalse((root / "config" / "review_memory.json").exists())
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["meta"]["party_role"] = "乙方"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            batch = self._run(root, plan, with_context=False)
            report = self._report(root)
            self.assertEqual((2, 2), (batch.returncode, report.returncode))
            self.assertIn("审查立场", report.stderr)
            self.assertFalse((root / "report-standalone.md").exists())

    def test_both_reports_share_the_plan_identity(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        del plan["meta"]["party_role"]
        del plan["meta"]["client_name"]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            batch = self._run(root, plan, "--party-role", "party_a", with_context=False)
            self.assertEqual(0, batch.returncode, batch.stderr)
            report = self._report(root, "--execution", str(root / "execution.json"),
                                  "--revised-docx", str(root / "revised.docx"))
            self.assertEqual(0, report.returncode, report.stderr)
            for filename in ("report.md", "report-standalone.md"):
                content = (root / filename).read_text(encoding="utf-8")
                self.assertIn("致：甲公司", content)
                self.assertIn("- 审查立场：甲方", content)
                self.assertIn("- 客户名称：甲公司", content)

    def test_invalid_explicit_intensity_does_not_fall_back_to_strong(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["meta"]["review_intensity"] = "常規"
        for arguments, with_context in (((), False), ((), True), (("--review-intensity", "随便"), False)):
            with self.subTest(arguments=arguments, with_context=with_context), TemporaryDirectory() as tmp:
                root = Path(tmp)
                selected_plan = GATED_PLAN if arguments else plan
                batch = self._run(root, selected_plan, *arguments, with_context=with_context)
                self.assertEqual(2, batch.returncode, batch.stderr)
                self.assertIn("审查口径", batch.stderr)
                self.assertFalse((root / "revised.docx").exists())
                self.assertFalse((root / "config" / "review_memory.json").exists())
                if not arguments:
                    report = self._report(root)
                    self.assertEqual(2, report.returncode, report.stderr)
                    self.assertIn("审查口径", report.stderr)

    def test_freeform_signing_conclusion_blocks_both_outputs(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["summary"]["core_conclusion"] = "建议直接签署"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            batch = self._run(root, plan)
            report = self._report(root)
            for result in (batch, report):
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertIn("签署结论", result.stderr)
            for filename in ("revised.docx", "report.docx", "report-standalone.md", "execution.json"):
                self.assertFalse((root / filename).exists())

    def test_same_plan_log_cannot_verify_a_different_revised_docx(self) -> None:
        plan = json.loads(json.dumps(GATED_PLAN))
        plan["findings"][2]["target_text"] = "乙方向甲方提供设备一批"
        with TemporaryDirectory() as tmp:
            first = Path(tmp) / "first"
            second = Path(tmp) / "second"
            first.mkdir()
            second.mkdir()
            initial = self._run(first, plan, validate=True)
            self.assertEqual(0, initial.returncode, initial.stderr)
            document_part = "word/document.xml"
            with zipfile.ZipFile(first / "input.docx") as archive:
                changed = archive.read(document_part).decode().replace("提供设备一批", "供应设备一批").replace("地直", "地址")
            revision = self._run(second, plan, validate=True, extra_files={document_part: changed})
            self.assertEqual(0, revision.returncode, revision.stderr)
            first_log = self._load(first / "execution.json")["delivery"]
            second_log = self._load(second / "execution.json")["delivery"]
            self.assertEqual(first_log["plan_fingerprint"], second_log["plan_fingerprint"])
            self.assertNotEqual(first_log["revised_docx_sha256"], second_log["revised_docx_sha256"])

            for use_docx in (None, second / "revised.docx", first / "revised.docx"):
                with self.subTest(use_docx=use_docx):
                    options = ["--revised-docx", str(use_docx)] if use_docx else []
                    run = self._report(second, "--execution", str(first / "execution.json"), *options)
                    self.assertEqual(0, run.returncode, run.stderr)
                    content = (second / "report-standalone.md").read_text(encoding="utf-8")
                    if use_docx == first / "revised.docx":
                        self.assertIn("- 处理：已在原文批注", content)
                        self.assertIn("（已在 Word 里直接更正）", content)
                    else:
                        self.assertNotIn("- 处理：已在原文批注", content)
                        self.assertNotIn("（已在 Word 里直接更正）", content)
                        self.assertIn("缺少可核验的批注记录", content)
                        self.assertIn("执行日志无法核验更正结果", content)


if __name__ == "__main__":
    unittest.main()
