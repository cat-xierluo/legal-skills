"""Read actual source/template inventory, not an individual legal decision."""
from datetime import date
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class PropertyLeaseExitSourceReference(unittest.TestCase):
    def test_exit_row_is_partially_pending_with_specific_lease_basis(self):
        result = inventory(as_of=date(2027, 1, 2))
        target, = [r for r in result["rows"]
                   if r["risk"] == "解约和腾退机制缺失"]
        self.assertEqual(target["status"], "待核验")
        self.assertEqual(target["checked_on"], "2027-01-01")
        for marker in ("第722", "730", "733—734", "法释〔2020〕15号第1、10、20—21、25条"):
            self.assertIn(marker, target["verified_scope"])
        prior, = [r for r in result["rows"]
                  if r["risk"] == "押金退还条件过于模糊"]
        self.assertEqual(prior["checked_on"], "2026-12-30")
        self.assertFalse(result["unmatched_bindings"])

    def test_synthetic_branch_conditions_are_present_in_actual_template(self):
        ref = ROOT / "references"
        row = next(x for x in (ref / "contract-types/02-lease/property-lease.md").read_text().splitlines()
                   if x.startswith("| 解约和腾退机制缺失 |"))
        for marker in ("无正当理由", "合理支付期届满仍未支付",
                       "不定期租赁", "合理期限前通知", "继续使用且出租人不异议",
                       "返还状态", "优先承租也非自动续订固定期限", "行权期限", "不重复计赔", "剩余履行期短于合理替代交易期"):
            self.assertIn(marker, row)
        page = (ref / "general-contract-legal-sources.md").read_text()
        for marker in ("租赁解除与返还专项（2027-01-01 UTC）",
                       "第722条", "第730条", "第733—734条", "第69条",
                       "施行前的履行争议", "第三编第四章和第五章",
                       "具体适用仍待核", "不是即时腾退的依据",
                       "旧第232条明定出租人解除不定期租赁须提前合理通知承租人",
                       "现行第730条将合理提前通知义务写为双方",
                       "不能仅凭持续履行即套用第十四章租赁分则全部条文",
                       "第10条", "仅指提起诉讼，不自动扩展到仲裁",
                       "第21条对优先承租权", "第25条", "第564条", "第565条"):
            self.assertIn(marker, page)
