"""Check scoped title and real-estate risk records."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class HousingNatureLeaseGiftSources(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "housing-nature-lease-gift-title-legal-sources.md"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P0" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        for name in ("realestate-sale-land-legal-sources.md", "housing-property-legal-sources.md", "marriage-family-gift-legal-sources.md", "authority-disposition-security-legal-sources.md"):
            self.assertTrue(any(r.get("source_doc") == name for r in result["rows"]))

    def test_housing_and_lease_boundaries(self):
        ref = ROOT / "references"
        doc = (ref / "housing-nature-lease-gift-title-legal-sources.md").read_text()
        for text in ("均非每笔交易必有的实际期限", "不能承诺免费续期", "不能把该申请规则套为住宅自动续期的前提", "不能一律套经济适用住房5年规则", "旧售仍按原规则", "或其他合法出租权材料", "第300条核管理约定", "第三人主张本身不等于已经妨害", "且应及时通知出租人"):
            self.assertIn(text, doc)
        for filename, risk, text in (("01-sale/commercial-housing.md", "房屋性质和交易限制未披露", "住宅建设用地自动续期不等于免费"), ("02-lease/property-lease.md", "出租人处分权或出租资格不完整", "第三人主张权利致不能使用收益")):
            row = next(line for line in (ref / "contract-types" / filename).read_text().splitlines() if line.startswith("| " + risk + " |"))
            self.assertIn(text, row)

    def test_gift_title_and_creditor_separation(self):
        ref = ROOT / "references"
        doc = (ref / "housing-nature-lease-gift-title-legal-sources.md").read_text()
        for text in ("真正的无偿赠与不满足合理价格要件", "自己的按份共有份额与处分整个共有物", "不能仅因无处分权宣告全部合同无效", "不能把所有亲属间赠与", "与第539条不合理价格等有偿情形", "不是赠与人的任意/法定撤销"):
            self.assertIn(text, doc)
        row = next(line for line in (ref / "contract-types/06-lending-gift/gift.md").read_text().splitlines() if line.startswith("| 赠与财产权属或处分资格不清 |"))
        self.assertIn("真正无偿赠与不满足一般善意取得合理价格条件", row)
