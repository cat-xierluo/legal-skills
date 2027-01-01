"""Check commercial rebate and bribery compliance boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class DistributionRebateCommercialBribery(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "distribution-rebate-commercial-bribery-legal-sources.md"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["risk"], "返利、折扣和促销支持口径不清")
        self.assertEqual(rows[0]["level"], "P1")
        self.assertEqual(rows[0]["status"], "待核验")
        self.assertFalse(result["unmatched_bindings"])

    def test_rebate(self):
        ref = ROOT / "references"
        doc = (ref / "distribution-rebate-commercial-bribery-legal-sources.md").read_text()
        for marker in ("2025-10-15施行", "历史第7条、19条", "第8条第一、二款", "明确禁止这些单位或个人接受贿赂", "支付经营者和接受折扣、佣金的经营者均须如实入账", "不能仅凭书面返利公式、合同名义、账面记载或交易对方同意认定合法"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/01-sale/distribution-sale.md").read_text().splitlines() if x.startswith("| 返利、折扣和促销支持口径不清 |"))
        self.assertIn("不以合同和入账形式替代真实合规", row)

    def test_responsibility(self):
        doc = (ROOT / "references/distribution-rebate-commercial-bribery-legal-sources.md").read_text()
        for marker in ("经营者工作人员的贿赂行为原则上归属于经营者", "负有个人责任的经营者法定代表人、主要负责人、直接责任人员", "不以行政违法一概推定合同全部无效", "既有纵向反垄断风险中的返利执行机制不同于本页所述商业贿赂条件"):
            self.assertIn(marker, doc)
