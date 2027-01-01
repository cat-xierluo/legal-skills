"""Check the information-return and customer confidentiality source boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class TradeSecretCustomerInformationReturn(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "trade-secret-customer-information-return-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_return_and_retention(self):
        ref = ROOT / "references"
        doc = (ref / "trade-secret-customer-information-return-legal-sources.md").read_text()
        for marker in ("2026-06-01施行", "令第41号同时废止", "非所有资料均受无条件销毁义务", "侵权前实际采取", "合法证据保全", "法定保存期限未届满"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/09-employment/confidentiality.md").read_text().splitlines() if x.startswith("| 返还销毁机制缺失 |"))
        self.assertIn("不以确认替代证据或法定责任", row)

    def test_customer_scope(self):
        ref = ROOT / "references"
        doc = (ref / "trade-secret-customer-information-return-legal-sources.md").read_text()
        for marker in ("单纯长期交易关系不足以认定", "因对员工个人信赖", "并非所有离职使用、披露均合法", "法定初步证据前提", "历史编号"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/03-service/brokerage.md").read_text().splitlines() if x.startswith("| 客户名单和交易信息保密边界不清 |"))
        self.assertIn("客户自主选择不当然免除其他义务", row)
