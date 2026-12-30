"""Synthetic precise source bindings for business reorganization risk."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class CorporateReorganizationSources(unittest.TestCase):
    def test_fifteen_pending_without_overwriting_prior_binding(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "corporate-reorganization-legal-sources.md"]
        self.assertEqual(len(rows), 15)
        self.assertEqual(len({r["file"] for r in rows}), 3)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        prior = [r for r in result["rows"] if r["file"].endswith("investment-agreement.md") and r["risk"] == "争议条款不可执行"]
        self.assertEqual(len(prior), 1)
        self.assertNotEqual(prior[0].get("source_doc"), "corporate-reorganization-legal-sources.md")

    def test_merger_and_asset_transfer_distinct(self):
        ref = ROOT / "references"
        page = (ref / "corporate-reorganization-legal-sources.md").read_text()
        for marker in (
            "持股百分之九十以上", "不超过本公司净资产百分之十",
            "两类免股东会情形均须董事会决议",
            "没有同样的30/45日清偿担保请求规定", "与债权人就清偿达成书面协议",
            "第2条第3项仅针对", "征求意见稿", "原合同继续有效",
            "对债务人未通知不生效",
        ):
            self.assertIn(marker, page)
        asset = (ref / "contract-types/12-corporate-investment/asset-acquisition.md").read_text()
        self.assertIn("催告未答复视不同意", asset)
        self.assertIn("债务加入", asset)

    def test_concentration_review_precedes_implementation(self):
        ref = ROOT / "references"
        page = (ref / "corporate-reorganization-legal-sources.md").read_text()
        for marker in (
            "全球营业额合计超过120亿元", "中国境内合计超过40亿元",
            "至少两方各超过8亿元", "低于门槛但有或可能有排除限制竞争效果证据",
            "两年内多次未达标集中依法合并核", "不得分拆规避",
            "初审30日", "进一步审查90日", "最长60日延长", "中止计时",
            "即使未办登记", "不得授权违法提前控制",
        ):
            self.assertIn(marker, page)
        invest = (ref / "contract-types/12-corporate-investment/investment-agreement.md").read_text()
        self.assertIn("法定前置不得由当事人单方豁免", invest)
        self.assertIn("不以交易价代营业额", invest)


if __name__ == "__main__":
    unittest.main()
