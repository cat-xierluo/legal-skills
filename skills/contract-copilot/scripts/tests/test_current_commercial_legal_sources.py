"""Offline reference/routing regression, not an automated legal judgment."""
from pathlib import Path
import unittest

REF = Path(__file__).resolve().parents[2] / "references"
PAGE = REF / "current-commercial-legal-sources.md"
TYPE = REF / "contract-types"


class CommercialSourcesTests(unittest.TestCase):
    def test_distinct_objections_and_trade_secret_procedure(self):
        page = PAGE.read_text()
        self.assertIn("第31条效力异议应在仲裁庭首次开庭前", page)
        self.assertIn("第37条另指法院受理诉讼后", page)
        self.assertIn("第22条民事责任与第39条举证规则不提供保全程序依据", page)
        row = (TYPE / "09-employment/confidentiality.md").read_text()
        self.assertIn("保全程序依据及合同救济另核", row)

    def test_source_versions_and_historical_boundary(self):
        text = PAGE.read_text(encoding="utf-8")
        for item in (
            "2026-03-01", "2025-06-01", "2025-10-15", "2024-08-27",
            "法释〔2019〕17号", "法释〔2024〕11号", "2020-01-01",
            "2015-05-01", "2020-09-01", "第72条", "历史文本第59条",
            "https://legalinfo.moj.gov.cn/", "https://www.court.gov.cn/fabu/xiangqing/207581.html",
            "https://xzfg.moj.gov.cn/front/law/detail?LawID=1764&Query=",
            "https://www.court.gov.cn/fabu/xiangqing/441281.html",
            "https://ipc.court.gov.cn/zh-cn/news/view-6249.html",
            "https://www.hnrd.gov.cn/content/2017/09/14/7252229.html",
            "2026-12-30", "不代表全部64种合同模板已经核完",
        ):
            self.assertIn(item, text)

    def test_nine_specific_risk_rows_route_to_source_page(self):
        expected = {
            "10-real-estate/land-grant.md": ["争议条款不可执行"],
            "12-corporate-investment/investment-agreement.md": ["争议条款不可执行"],
            "01-sale/movables-sale.md": ["付款条件和账期控制失衡"],
            "03-service/general-service.md": ["服务标准和验收规则未成体系"],
            "03-service/work-contract.md": ["验收标准和程序缺失"],
            "11-construction/construction.md": ["进度款、质保金和结算款节点模糊"],
            "11-construction/subcontracting.md": ["进度款、结算款和质保金口径不清"],
            "09-employment/confidentiality.md": ["保密信息定义过宽或过窄", "救济手段单一"],
        }
        count = 0
        for rel, names in expected.items():
            file = TYPE / rel
            self.assertEqual((file.parent / "../../current-commercial-legal-sources.md").resolve(), PAGE)
            lines = file.read_text(encoding="utf-8").splitlines()
            for name in names:
                row, = [line for line in lines if line.startswith(f"| {name} |")]
                cells = row.split("|")
                self.assertEqual(len(cells), 11)
                self.assertIn("../../current-commercial-legal-sources.md", cells[7])
                count += 1
        self.assertEqual(count, 9)

    def test_scope_distinctions_preserved(self):
        text = PAGE.read_text(encoding="utf-8")
        for token in ("若属于行政协议", "法定", "先据行政协议规定",
                      "两个中小企业之间", "订立合同时", "并及时支付",
                      "不是普遍的60日绝对上限", "拖延时从合理约定验收期限届满",
                      "不以此自动判定", "并拖欠", "不是所有迟延付款",
                      "不当然属于法定商业秘密", "不是所有保密合同争议自动倒置",
                      "不能机械套新条号", "本页不自动计算期限", "合成审查对照"):
            self.assertIn(token, text)
        land = (TYPE / "10-real-estate/land-grant.md").read_text(encoding="utf-8")
        self.assertIn("未核性质前不预设仲裁", land)


if __name__ == "__main__":
    unittest.main()
