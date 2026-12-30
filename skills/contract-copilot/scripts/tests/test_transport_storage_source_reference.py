"""Synthetic risk reference and pending-scope regression."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class TransportStorageSources(unittest.TestCase):
    def test_new_entries_remain_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "transport-storage-legal-sources.md"]
        self.assertEqual(len(rows), 17)
        self.assertEqual(len({r["file"] for r in rows}), 2)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_transport_limits_and_special_rules(self):
        ref = ROOT / "references"
        page = (ref / "transport-storage-legal-sources.md").read_text()
        for marker in (
            "2026-05-01", "2026-03-20", "法释〔2026〕8号",
            "666.67计算单位", "每千克2计算单位取较高者",
            "实际货物灭失价值", "不填实时值", "交付次日起连续7日",
            "集装箱连续15日", "连续60日未收到", "时效一年",
            "依第6条适用新法", "旧已终审再审适用旧规范",
            "保价与保险自愿", "不能定位按民法典本章",
            "不提供危险物品技术操作",
        ):
            self.assertIn(marker, page)
        template = (ref / "contract-types/03-service/transportation.md").read_text()
        self.assertIn("仅是按单证交付的初步证据", template)
        self.assertIn("免责因果由承运人证明", template)

    def test_warehouse_and_custody_not_conflated(self):
        ref = ROOT / "references"
        template = (ref / "contract-types/03-service/storage-custody.md").read_text()
        for marker in (
            "意思一致成立", "无偿保管人证明无故意重大过失可免责",
            "背书加保管人签章可转让提取权", "期满不取催告合理期限届满仍不取可提存",
            "不得以逾期为由直接没收或私卖", "普通仓储不当然适用危化法",
        ):
            self.assertIn(marker, template)


if __name__ == "__main__":
    unittest.main()
