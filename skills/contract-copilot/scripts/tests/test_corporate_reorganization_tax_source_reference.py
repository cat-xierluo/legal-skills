"""Check distinct tax treatment and timing for corporate reorganization."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class CorporateReorganizationTax(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "corporate-reorganization-tax-legal-sources.md"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["risk"], "税务和交割节点设计粗糙")
        self.assertEqual(rows[0]["status"], "待核验")
        self.assertEqual(rows[0]["level"], "P1")
        self.assertFalse(result["unmatched_bindings"])

    def test_vat(self):
        ref = ROOT / "references"
        doc = (ref / "corporate-reorganization-tax-legal-sources.md").read_text()
        for marker in ("财政部 税务总局公告2026年第13号，2026-01-30成文，自2026-01-01施行", "2026-08-10全文废止", "转让方为一般纳税人时，接收方亦应为一般纳税人", "四项条件均需满足", "不是普遍免税、零税率", "不泛化至所有资产交割"):
            self.assertIn(marker, doc)

    def test_corporate_income_tax(self):
        ref = ROOT / "references"
        doc = (ref / "corporate-reorganization-tax-legal-sources.md").read_text()
        for marker in ("国家税务总局公告2026年第13号，2026-07-08成文", "重组日在2026年1月1日以后的企业重组业务", "不能把超过50%解释为达到50%", "其余部分按一般性处理", "重组后连续12个月不得转让所得股权", "不将其等同居民企业股东", "特殊性税务处理不是免税"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/12-corporate-investment/merger-division.md").read_text().splitlines() if x.startswith("| 税务和交割节点设计粗糙 |"))
        self.assertIn("不以内部税负分担替代纳税义务", row)
