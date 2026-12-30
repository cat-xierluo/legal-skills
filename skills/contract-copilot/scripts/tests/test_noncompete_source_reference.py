"""Offline reference regression only; not a legal or model judgment test."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "references/contract-types/09-employment"


class NoncompeteReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (REF / "non-compete.md").read_text(encoding="utf-8")
        cls.rows = {
            cells[1].strip(): cells
            for line in cls.text.splitlines()
            if line.startswith("|")
            and (cells := line.split("|"))[2].strip() in {"P0", "P1", "P2"}
        }

    def test_penalty_requires_separate_labor_law_review(self):
        text = (ROOT / "references/contract-types/09-employment/non-compete.md").read_text()
        self.assertNotIn("超出部分不被支持", text)
        self.assertIn("是否调整及依据须按劳动争议规则另核", text)

    def test_official_sources_and_effective_dates_are_locatable(self):
        for token in (
            "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2023/art_0abfdd261c03417b949df19d869add8d.html",
            "法释〔2020〕26号", "https://www.court.gov.cn/fabu/xiangqing/282121.html",
            "2021-01-01", "法释〔2025〕12号",
            "https://www.court.gov.cn/fabu/xiangqing/472691.html", "2025-09-01",
            "第32条第1款", "2026-12-30",
        ):
            self.assertIn(token, self.text)

    def test_risk_rows_have_specific_basis_and_keep_distinctions(self):
        scenarios = {
            "适用主体超范围": "第13条第1款",
            "竞业边界过宽": "第13条第2款",
            "与保密协议分工不清": "第14条",
            "解除机制缺失": "第38、39条",
            "离职后补偿未约定": "第36、37条",
            "支付条件不清晰": "第37、38条",
            "违约金明显失衡": "第15条",
            "举证路径缺失": "待核",
        }
        self.assertEqual(set(self.rows), set(scenarios))
        for name, expected in scenarios.items():
            with self.subTest(name=name):
                self.assertEqual(len(self.rows[name]), 11)
                self.assertIn(expected, self.rows[name][7])
        for text in ("不生效", "超出部分无效", "离职后不超过二年", "30%",
                     "最低工资", "不将本章现行规则机械追溯",
                     "其他法源未在本次逐条核验", "legal_basis", "合成审查对照"):
            self.assertIn(text, self.text)

    def test_employment_and_equity_reference_route_exists(self):
        self.assertIn("(non-compete.md)", (REF / "employment-contract.md").read_text(encoding="utf-8"))
        self.assertIn("../12-corporate-investment/equity-incentive.md", self.text)
        self.assertTrue((REF / "../12-corporate-investment/equity-incentive.md").is_file())


if __name__ == "__main__":
    unittest.main()
