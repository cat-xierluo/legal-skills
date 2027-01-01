"""Effective-date judicial source and exact binding regression (synthetic)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class TrademarkJudicialTimeSources(unittest.TestCase):
    def test_rechecked_judicial_source_bindings_pending(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if "法释〔2026〕22号" in r.get("verified_scope", "")]
        self.assertEqual(len(rows), 7)
        self.assertEqual(len({r["file"] for r in rows}), 2)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertTrue(all("future_effective_on" not in r and r["checked_on"] == "2027-01-01" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertEqual(sum(r.get("source_doc") == "trademark-judicial-time-sources.md" for r in rows), 1)

    def test_judicial_and_administrative_rules_are_distinct(self):
        ref = ROOT / "references"
        page = (ref / "trademark-judicial-time-sources.md").read_text()
        for marker in (
            "12-28签发、12-29公开", "2027-01-01施行", "人工复核正式全文",
            "旧事实延续至新法后", "两类原则均保留法定例外",
            "复审决定作出日", "未经驳回复审而初审公告期满核准的看初审公告",
            "经驳回复审而初审公告期满核准的看驳回复审决定",
            "准予注册或不予注册复审决定", "其他看相应核准注册决定",
            "申请撤销时或主管部门依职权启动撤销程序时",
            "处罚较轻或不认定违法", "程序问题：行为作出时法",
            "注册公告不满一年", "三个月异议期", "尚未审结的一审、二审",
            "法释〔2002〕1号、法释〔2014〕4号", "废止日为2027-01-01",
            "不因日期变化自动晋级",
        ):
            self.assertIn(marker, page)
        technology = (ref / "technology-ip-legal-sources.md").read_text()
        self.assertIn("旧注册的无效/复审之新行政决定程序按新法、实体按核准注册当日法", technology)
        self.assertIn("须与712号行政业务规则分开", technology)
        assign = (ref / "contract-types/04-ip/trademark-assignment.md").read_text()
        self.assertIn("不以公告712行政处理规则替代司法解释", assign)
        license = (ref / "contract-types/04-ip/trademark-license.md").read_text()
        self.assertIn("不得一概追溯行使新解除权", license)


if __name__ == "__main__":
    unittest.main()
