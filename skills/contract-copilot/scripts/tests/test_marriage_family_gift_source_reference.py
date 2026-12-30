"""Check family-law source bindings using public references, not case data."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class MarriageFamilyGiftSources(unittest.TestCase):
    def test_bindings_remain_pending(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "marriage-family-gift-legal-sources.md"]
        self.assertEqual(len(rows), 18)
        self.assertEqual(len({r["file"] for r in rows}), 4)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_identity_property_and_third_party(self):
        doc = (ROOT / "references/marriage-family-gift-legal-sources.md").read_text()
        for marker in ("2025-02-01", "2025-05-10", "届满后另30日",
                       "诉讼离婚非登记冷静期", "不等同撤销离婚身份关系",
                       "解释（一）第37条", "相对人知道约定", "婚姻较短且给予方无重大过错",
                       "不能把父母出资所形成的房屋一律定为个人财产",
                       "恶意串通损害配偶权益有证据时例外"):
            self.assertIn(marker, doc)

    def test_child_and_gift_rights(self):
        ref = ROOT / "references"
        doc = (ref / "marriage-family-gift-legal-sources.md").read_text()
        for marker in ("8周岁以上尊重真实意愿", "不得", "不能将免付约定解释为子女永远丧失法定权益",
                       "另一方同意例外", "第522条第2款", "附义务并不自动等于不可任意撤销",
                       "继承人以外的个人或组织", "遗嘱冲突部分无效",
                       "供养费一般不补偿", "偿还已支付供养费"):
            self.assertIn(marker, doc)
        tab = (ref / "contract-types/08-marriage-family/divorce-agreement.md").read_text()
        self.assertIn("离婚协议给予子女财产的履行及撤销边界未核", tab)
        self.assertIn("不得单方撤销", tab)


if __name__ == "__main__":
    unittest.main()
