"""Check scoped source inventory and concrete contract risk rows."""
from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class ProbationCapitalTitleSources(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "probation-capital-title-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["level"] == "P0" and r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for doc in ("labor-employment-legal-sources.md", "company-capital-legal-sources.md", "company-governance-incentive-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == doc for r in result["rows"]))

    def test_trial_scope(self):
        row = next(line for line in (ROOT / "references/contract-types/09-employment/employment-contract.md").read_text().splitlines() if line.startswith("| 试用期设计违法 |"))
        for marker in ("最长一月", "最长二月", "最长六月", "仅一次", "任务期限或不足三个月不得约", "所约期限为合同期限", "第14—15条"):
            self.assertIn(marker, row)

    def test_capital_and_title_scope(self):
        doc = (ROOT / "references/probation-capital-title-legal-sources.md").read_text()
        for marker in ("出席股东会的表决权", "既有已发行股份的50%", "非货币出资仍须股东会决议", "不能由程序瑕疵直接认定合同无效", "不能对抗善意相对人", "2024-07-01前事项", "不得套有限公司对公司主张规则"):
            self.assertIn(marker, doc)
