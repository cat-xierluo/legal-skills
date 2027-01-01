"""Contract-focused regression for manually rechecked State Council Order 853."""
from datetime import date
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class ConstructionHazardEffective2027(unittest.TestCase):
    def test_exact_row_rechecked_not_automatically_verified(self):
        result = inventory(as_of=date(2027, 1, 2))
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "construction-safety-fees-lease-renovation-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        safety = next(r for r in rows if r["risk"] == "安全责任和安全费用安排笼统")
        lease = next(r for r in rows if r["risk"] == "装修、改造和审批责任不清")
        self.assertEqual(safety["checked_on"], "2027-01-01")
        self.assertNotIn("future_effective_on", safety)
        self.assertIn("国务院令853号第", safety["verified_scope"])
        self.assertEqual(lease["checked_on"], "2026-12-30")
        self.assertFalse(result["unmatched_bindings"])

    def test_hazard_duties_do_not_replace_fees_or_contract_scope(self):
        ref = ROOT / "references"
        doc = (ref / "construction-safety-fees-lease-renovation-legal-sources.md").read_text()
        row = next(x for x in (ref / "contract-types/11-construction/construction.md").read_text().splitlines()
                   if x.startswith("| 安全责任和安全费用安排笼统 |"))
        for marker in ("第60条明确2027-01-01施行", "建筑施工单位不以人员超过100人为前提",
                       "每月至少1次", "每季度至少参加1次", "检查报告至少保存3年",
                       "自验收通过之日起3日内", "不另设安全生产费用费率",
                       "不以合同签署日或当前审查日一律决定适用", "相关规范已经修改或废止",
                       "处罚决定时的新规定较轻或者不认为违法"):
            self.assertIn(marker, doc)
        self.assertIn("国务院令853号", row)
        self.assertIn("财资〔2022〕136号第16—19条", row)
        self.assertIn("不以合同分配免除法定职责", row)
        self.assertNotIn("查核日尚未生效", doc)
