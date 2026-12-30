"""Check non-cash contribution valuation, transfer and default boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class CapitalContributionPerformance(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "capital-contribution-performance-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "company-capital-legal-sources.md" for r in result["rows"]))
        self.assertTrue(any(r.get("source_doc") == "authority-disposition-security-legal-sources.md" for r in result["rows"]))

    def test_value_and_transfer(self):
        doc = (ROOT / "references/capital-contribution-performance-legal-sources.md").read_text()
        for marker in ("各方自行确认价值不能替代法定评估", "除另有约定外不因此当然补足出资", "法院指定合理补正期限", "实际交付后的相应股东权利", "仅登记但未实际交付", "不以验资或合同签署替代实际交付"):
            self.assertIn(marker, doc)

    def test_default_and_time(self):
        doc = (ROOT / "references/capital-contribution-performance-legal-sources.md").read_text()
        for marker in ("2024-07-01施行", "与2024年新法不一致的旧规则不得替代新法", "不把草案措施当作现行规则", "不能对所有后续股东一概连带", "至少60日宽限", "丧失的是未缴纳出资的股权", "自收到通知起30日内起诉", "不能合同约定到期自动全部除名"):
            self.assertIn(marker, doc)
        row = next(x for x in (ROOT / "references/contract-types/12-corporate-investment/capital-contribution.md").read_text().splitlines() if x.startswith("| 瑕疵出资责任不足 |"))
        self.assertIn("不约定到期自动全部除名", row)
