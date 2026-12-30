"""Validate source bindings and scope distinctions without transaction data."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class CompanyGovernanceIncentiveSources(unittest.TestCase):
    def test_pending_and_prior_scope(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "company-governance-incentive-legal-sources.md"]
        self.assertEqual(len(rows), 20)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        ref = ROOT / "references/contract-types/12-corporate-investment"
        self.assertIn("company-capital-legal-sources.md", (ref / "equity-transfer.md").read_text())
        self.assertIn("corporate-reorganization-legal-sources.md", (ref / "merger-division.md").read_text())

    def test_company_types_and_capital(self):
        doc = (ROOT / "references/company-governance-incentive-legal-sources.md").read_text()
        for marker in ("漏通知股东自知道或应知起60日", "决议作出后1年",
                       "出席股东所持表决权为分母", "连续持股180日",
                       "股份公司默认无优先认购", "10日通知债权人",
                       "弥亏减资不得向股东分配", "不预设某种对赌一律有效或无效",
                       "向特定对象发行证券另核", "征求意见稿"):
            self.assertIn(marker, doc)

    def test_current_listed_incentive_and_tax_scope(self):
        ref = ROOT / "references"
        doc = (ref / "company-governance-incentive-legal-sources.md").read_text()
        for marker in ("2025-03-27", "薪酬与考核委员会", "排除独立董事",
                       "不因此推断现存监事当然有资格", "配偶、父母、子女",
                       "未行权期权当已拥有股权", "非所有离职权益无条件归零",
                       "2016-09-01", "2027-12-31", "期间离职须离职前缴清",
                       "废止101号第二条第（一）项旧12月规则", "单独计税"):
            self.assertIn(marker, doc)
        table = (ref / "contract-types/12-corporate-investment/equity-incentive.md").read_text()
        self.assertIn("非上市符合101号规定全条件且备案才可递延", table)
        self.assertIn("未行权", table)


if __name__ == "__main__":
    unittest.main()
