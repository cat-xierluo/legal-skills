"""Scope checks of signatory authority and collateral law with no real records."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class AuthorityDispositionSecuritySources(unittest.TestCase):
    def test_pending_and_prior_scope(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "authority-disposition-security-legal-sources.md"]
        self.assertEqual(len(rows), 10)
        self.assertEqual(len({r["file"] for r in rows}), 7)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for doc in ("guarantee-legal-sources.md", "general-contract-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == doc for r in result["rows"]))

    def test_authority_and_special_guarantees(self):
        doc = (ROOT / "references/authority-disposition-security-legal-sources.md").read_text()
        for marker in ("相对人证明外观", "被代理人证明相对人", "真章不当然证明有权",
                       "上市公司不适用后两项", "一人有限责任公司为其股东担保",
                       "不能清偿部分的1/2", "不能清偿部分的1/3", "不是固定赔偿率"):
            self.assertIn(marker, doc)

    def test_disposition_and_registration(self):
        ref = ROOT / "references"
        doc = (ref / "authority-disposition-security-legal-sources.md").read_text()
        for marker in ("不得仅因签约时无处分权认定无效", "限制措施已解除", "概括描述能合理识别",
                       "不得等同登记或交付已完成", "现行法默认抵押期间可转让", "不能因原担保无效一概认定反担保无效",
                       "不能套为所有合伙人出资规则"):
            self.assertIn(marker, doc)
        self.assertIn("不当然使抵押合同无效", (ref / "contract-types/06-lending-gift/private-lending.md").read_text())


if __name__ == "__main__":
    unittest.main()
