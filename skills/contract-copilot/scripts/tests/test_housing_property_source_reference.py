"""Verify actual public legal-source rows and distinctions; no legal adjudication."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class HousingPropertySourceReferenceTests(unittest.TestCase):
    def test_exact_bindings_and_prior_contract_rows(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "housing-property-legal-sources.md"}
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum(r["status"] == "已核原文" for r in rows.values()), 11)
        self.assertEqual(sum(r["status"] == "待核验" for r in rows.values()), 9)
        self.assertFalse(result["unmatched_bindings"])
        for name, scope in (
            ("住房实名与备案责任缺失", "民法典第706条"),
            ("住宅押金扣减与非法腾退缺少边界", "住房租赁条例第2、9—12、49条"),
            ("合同性质混同（中介/委托/行纪）", "住房租赁条例第2、25、36条"),
            ("转租和共享使用边界不清", "民法典第716—719条"),
            ("物业费主体及禁用催收措施未核", "物业管理条例第41条"),
            ("终止后资料和现场交接安排缺失", "民法典第949—950条"),
        ):
            self.assertIn(scope, rows[name]["verified_scope"])
        for name in ("押金退还条件过于模糊", "解约和腾退机制缺失"):
            r, = [r for r in result["rows"] if r["risk"] == name]
            self.assertEqual(r["source_doc"], "general-contract-legal-sources.md")

    def test_distinct_actual_rules(self):
        ref = ROOT / "references"
        page = (ref / "housing-property-legal-sources.md").read_text()
        for marker in (
            "2025-09-15", "国务院令812号", "城镇国有土地上住房租赁",
            "未登记备案不影响合同效力", "知道或应知转租后六个月未异议",
            "禁止代收代付住房租金/押金", "达主管部门规定标准",
            "参与表决面积和人数均过半数同意", "不得停止水、电、热、燃气",
            "业主负连带缴纳责任", "不得请求终止后物业费",
            "可请求该期间费用", "不能直接照搬",
        ):
            self.assertIn(marker, page)
        lease = (ref / "contract-types/02-lease/property-lease.md").read_text()
        self.assertIn("仅未约定违反保证的后果，应结合事实与适用规则判断等级", lease)
        self.assertIn("不把缺备案约定成一律合同无效", lease)
        broker = (ref / "contract-types/03-service/brokerage.md").read_text()
        self.assertIn("不得以通用代理授权规避住房租赁法定禁令", broker)
