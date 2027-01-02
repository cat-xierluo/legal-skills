"""Check actual source bindings and legal distinctions, not adjudication."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class TechnologyIPSourceTests(unittest.TestCase):
    def test_bindings_and_rechecked_effective_are_pending(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "technology-ip-legal-sources.md"}
        self.assertEqual(len(rows), 26)
        self.assertEqual(sum(r["status"] == "已核原文" for r in rows.values()), 13)
        self.assertEqual(sum(r["status"] == "待核验" for r in rows.values()), 13)
        self.assertFalse(result["unmatched_bindings"])
        rechecked = [r for r in rows.values() if r.get("checked_on") == "2027-01-01"]
        self.assertEqual(len(rechecked), 8)
        self.assertTrue(all("future_effective_on" not in r and
                            r["status"] == "待核验" for r in rechecked))
        for name, scope in (
            ("成果和改进成果归属留白", "民法典第859—861、875—876条"),
            ("技术秘密转让及使用许可范围未核", "民法典第850、862—864、868—875条"),
            ("转让登记和生效时点不清", "专利法第10条"),
            ("作品类型和创作关系识别错误", "著作权法第11—19条"),
            ("跨年商标申请及异议期限适用不清", "公告712号第2、4、10—11条"),
            ("质量控制义务缺失", "2026商标法（2027-01-01起施行）第55条"),
        ):
            self.assertIn(scope, rows[name]["verified_scope"])

    def test_distinct_current_and_historical_rules(self):
        ref = ROOT / "references"
        page = (ref / "technology-ip-legal-sources.md").read_text()
        for marker in (
            "变动自登记日生效", "权利从核准后的公告日取得",
            "合同生效起三个月内备案", "许可备案不影响合同效力",
            "委托作品无明确约定默认受托人", "登记证明为初步证据",
            "未明确转让/许可的权利未经同意不得行使",
            "不将其写为一概免费", "合理分担", "他方同意或追认，否则无效",
            "开放许可期间不得独占或排他许可", "2021-06-01前外观设计申请",
            "2026-12-28签发、12-30公开", "2027-01-01施行，已复核",
            "旧注册的无效/复审之新行政决定程序按新法、实体按核准注册当日法",
            "此前提出的撤销/复审而以后决定程序新、实体旧",
            "2027-01-01前仍三个月、当日及以后两个月",
            "不自动裁定所有合同民事效力", "已经人工重核施行状态",
        ):
            self.assertIn(marker, page)
        patent = (ref / "contract-types/04-ip/patent.md").read_text()
        self.assertIn("权利自登记日转移", patent)
        self.assertNotIn("普通可再许可", patent)
        mark = (ref / "contract-types/04-ip/trademark-assignment.md").read_text()
        self.assertIn("受让人于转让核准后的公告日起取得商标专用权", mark)
        self.assertIn("2026修订商标法自2027-01-01施行", mark)
