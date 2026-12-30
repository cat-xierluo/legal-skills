"""Check distinct value, custody, and proceeds source boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class SecurityValueCustodyProceeds(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "security-value-custody-proceeds-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for name in ("guarantee-legal-sources.md", "authority-disposition-security-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == name for r in result["rows"]))

    def test_mortgage_and_custody(self):
        ref = ROOT / "references"
        doc = (ref / "security-value-custody-proceeds-legal-sources.md").read_text()
        for marker in ("抵押人不恢复又不补担保", "不能将纯市场波动", "抵押人、债务人可能不同", "出质人可请求提存", "因不可归责于质权人的事由", "监管人未实际履责时质权未设立", "不可把保管人一律等同于质权人"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/05-guarantee/mortgage.md").read_text().splitlines() if x.startswith("| 价值波动和补足机制缺失 |"))
        self.assertIn("不以一般市场波动当然要求提前清偿", row)

    def test_pledge_proceeds(self):
        ref = ROOT / "references"
        doc = (ref / "security-value-custody-proceeds-legal-sources.md").read_text()
        for marker in ("合同另有约定除外", "先冲抵收取费用", "不能把股权分红、转让价款、应收账款本身的回款全部同作孳息", "不得把主债权尚未到期的一切回款直接归质权人", "超债权金额归出质人"):
            self.assertIn(marker, doc)
        rows = (ref / "contract-types/05-guarantee/pledge.md").read_text().splitlines()
        self.assertIn("保留出质人法定救济", next(x for x in rows if x.startswith("| 质物保管责任不清 |")))
        self.assertIn("不当然归质权人所有", next(x for x in rows if x.startswith("| 质押收益归属和控制机制缺失 |")))
