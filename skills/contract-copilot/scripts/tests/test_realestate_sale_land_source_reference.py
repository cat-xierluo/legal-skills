"""Verify targeted real-estate source and pending bindings, with no real case input."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class RealEstateSaleLandSources(unittest.TestCase):
    def test_bindings_pending_and_prior_scope_intact(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "realestate-sale-land-legal-sources.md"]
        self.assertEqual(len(rows), 23)
        self.assertEqual(len({r["file"] for r in rows}), 4)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        ref = ROOT / "references" / "contract-types"
        self.assertIn("current-commercial-legal-sources.md", (ref / "10-real-estate/land-grant.md").read_text())
        self.assertEqual((ref / "01-sale/secondhand-housing.md").read_text().count("general-contract-legal-sources.md"), 2)

    def test_sales_notice_and_registration_distinct(self):
        page = (ROOT / "references/realestate-sale-land-legal-sources.md").read_text()
        for marker in (
            "起诉前取得许可可以有效", "仅以预售合同未登记备案主张无效不支持",
            "即使未写入合同", "2020修正删除原司法解释第14条3%条款",
            "部门规章", "绝对值不超3%据实结算", "按套预售平面图/尺寸误差",
            "未建成房屋从交付使用日起90日", "已竣工房屋从合同订立日起90日",
            "出卖人原因无法登记", "不能直接停还", "不能等同所有投资商铺",
            "2025-07-24", "查封前合法占有", "停止处分与具备登记条件后排除执行不同",
        ):
            self.assertIn(marker, page)

    def test_land_types_and_historical_conditions_separate(self):
        ref = ROOT / "references"
        page = (ref / "realestate-sale-land-legal-sources.md").read_text()
        for marker in (
            "开发投资总额达到25%以上", "不把此25%与预售工程资金25%视为相同计算口径",
            "2020修正删除原第9、11、16条", "未办理变更登记而认无效",
            "开发区管委会出让合同无效", "解释实施前订立",
            "划拨房地产转让依法报有权政府批准", "房地一体",
        ):
            self.assertIn(marker, page)
        transfer = (ref / "contract-types/10-real-estate/land-transfer.md").read_text()
        self.assertIn("不以旧条机械判无效/补正", transfer)


if __name__ == "__main__":
    unittest.main()
