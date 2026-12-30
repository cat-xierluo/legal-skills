"""Check investment access, contract validity and security review conditions."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class InvestmentAccessSecurityReview(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "investment-access-security-review-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "corporate-reorganization-legal-sources.md" for r in result["rows"]))

    def test_access_and_validity(self):
        doc = (ROOT / "references/investment-access-security-review-legal-sources.md").read_text()
        for marker in ("2024-11-01施行", "清单外按内外资一致原则管理", "不能单以未办行政批准或登记认定无效或未生效", "生效裁判前清单调整", "不把所有自然人股权持有一概定为违规", "不能把政务处分条款直接等同民事合同无效"):
            self.assertIn(marker, doc)

    def test_security_decision(self):
        doc = (ROOT / "references/investment-access-security-review-legal-sources.md").read_text()
        for marker in ("包括通过并购取得境内企业股权或资产", "任何一项结果不得替代另一项义务", "作出相应决定前和审查期间不得实施投资", "附条件通过必须依法按实际附加条件实施", "投资方案变更时依规定重新申报", "不得把机关收件回执"):
            self.assertIn(marker, doc)
        row = next(x for x in (ROOT / "references/contract-types/12-corporate-investment/asset-acquisition.md").read_text().splitlines() if x.startswith("| 交割条件不可验证 |"))
        self.assertIn("未获依法允许不实施", row)
