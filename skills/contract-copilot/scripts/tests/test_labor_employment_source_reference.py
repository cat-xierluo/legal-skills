"""Verify bound public employment-law references, not legal adjudication."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class LaborEmploymentSourceReferenceTests(unittest.TestCase):
    def test_exact_bindings(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "labor-employment-legal-sources.md"}
        self.assertEqual(len(rows), 29)
        self.assertEqual(sum(r["status"] == "已核原文" for r in rows.values()), 21)
        self.assertEqual(sum(r["status"] == "待核验" for r in rows.values()), 8)
        self.assertFalse(result["unmatched_bindings"])
        for name, scope in (
            ("社保放弃和补贴替代约定违法", "法释〔2025〕12号第19条"),
            ("未签书面劳动合同及二倍工资范围未核", "法释〔2025〕12号第6—9条"),
            ("关联单位交替用工及工龄认定未核", "法释〔2020〕26号第46条"),
            ("派遣比例超限", "劳务派遣暂行规定第4、25—28条"),
            ("返聘关系及超龄法定权益被机械认定", "五部门令56号第2、5—6、23条"),
            ("超龄工伤保障被错误排除", "五部门令56号第15、19条"),
            ("无专项培训仍约定服务期", "法释〔2025〕12号第12条"),
        ):
            self.assertIn(scope, rows[name]["verified_scope"])
        self.assertEqual(rows["超龄工伤保障被错误排除"]["status"], "待核验")

    def test_distinct_rules_and_exceptions(self):
        ref = ROOT / "references"
        page = (ref / "labor-employment-legal-sources.md").read_text()
        for marker in (
            "2025-09-01", "2026-07-01", "第32条第一款",
            "含第32条第二款", "不足月按实际工作日", "故意/重大过失",
            "未及时补签本身不产生该期间二倍工资",
            "此前司法解释与新规不一致依新规",
            "实际损失赔偿", "不等于返还工资",
            "不能推定所有外包发包方承担相同责任",
            "不能混用集团总人数或外包人头", "弹性延迟退休期间",
            "个人不负工伤保险费", "商业意外险仅补充、不替代工伤责任",
            "相关实施与地方经办细则本次未核完整", "不是对所有超龄用工认定劳动关系",
        ):
            self.assertIn(marker, page)
        retired = (ref / "contract-types/09-employment/reemployment.md").read_text()
        self.assertIn("不能仅凭退休或领取待遇一概认定为劳动或劳务关系", retired)
        self.assertNotIn("用商业保险和过错分担替代工伤逻辑", retired)
        self.assertNotIn("不构成新的劳动关系", retired)
