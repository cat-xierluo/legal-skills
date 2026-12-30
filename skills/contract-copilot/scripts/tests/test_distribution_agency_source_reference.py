"""Synthetic reference and evidence-boundary regressions."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class DistributionAgencySources(unittest.TestCase):
    def test_new_references_are_pending(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "distribution-agency-legal-sources.md"]
        self.assertEqual(len(rows), 13)
        self.assertTrue(all(r["status"] == "待核验" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertEqual(len({r["file"] for r in rows}), 3)

    def test_franchise_and_competition_not_label_based(self):
        ref = ROOT / "references"
        page = (ref / "distribution-agency-legal-sources.md").read_text()
        for marker in (
            "2026-02-01", "111号", "均低于5%", "均低于1亿元",
            "均低于15%", "合并计算", "特殊行业", "有排除限制竞争证据",
            "不建议分拆", "不承担任何实质性商业或经营风险",
            "2007-05-01", "第33条", "至少两个直营店经营超过一年",
            "首次签约后十五日内", "至少签约前三十日", "原条件相同续约",
            "未规定全国固定日数", "第50条适用行为发生时",
            "施行前已生效裁判的再审不适用",
        ):
            self.assertIn(marker, page)
        sale = (ref / "contract-types/01-sale/distribution-sale.md").read_text()
        self.assertIn("普通经销不自动套特许", sale)
        self.assertIn("不能仅凭建议价名称、代理标签或阈值认合法", sale)
        self.assertIn("sale-consumer-legal-sources.md", sale)

    def test_distinct_fee_and_causation_rules(self):
        ref = ROOT / "references"
        agency = (ref / "contract-types/03-service/commission-agency.md").read_text()
        for marker in (
            "费用默认由行纪人负担", "未同意时行纪人补差",
            "特别价格指示不得违背", "第三人不履约致委托人损失原则赔偿另约例外",
            "有市场定价商品且委托人无相反意思", "完成或部分完成应付相应报酬",
        ):
            self.assertIn(marker, agency)
        brokerage = (ref / "contract-types/03-service/brokerage.md").read_text()
        self.assertIn("未促成不得请求报酬但可按约请求必要费用", brokerage)
        self.assertIn("实际利用中介提供的订约机会或媒介服务", brokerage)
        self.assertIn("housing-property-legal-sources.md", brokerage)


if __name__ == "__main__":
    unittest.main()
