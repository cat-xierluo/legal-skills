"""Verify precise reference and fact-dependent lending boundaries (synthetic)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class LendingFinancingSourceTests(unittest.TestCase):
    def test_new_bindings_remain_pending(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "lending-financing-legal-sources.md"}
        self.assertEqual(len(rows), 16)
        self.assertTrue(all(r["status"] == "待核验" for r in rows.values()))
        self.assertFalse(result["unmatched_bindings"])
        for name, scope in (
            ("出借主体与业务性质适用错误", "法释〔2020〕27号"),
            ("金融个人贷款综合融资成本明示缺失", "金规〔2026〕2号第1—5、8—11项"),
            ("借款真实交付关系不清", "民法典第667—671、679条"),
            ("本息重结算或利息资本化突破保护", "第25—27、31条"),
            ("历史借贷利率适用时点未核", "第25、28—29、31条"),
            ("借新还旧与新旧担保责任错配", "法释〔2020〕28号第16条"),
        ):
            self.assertIn(scope, rows[name]["verified_scope"])

    def test_separate_legal_bases_and_time(self):
        ref = ROOT / "references"
        page = (ref / "lending-financing-legal-sources.md").read_text()
        for marker in (
            "2026-08-01", "金规〔2026〕2号", "七类组织",
            "自然人之间从实际提供借款成立", "实际出借金额为本金",
            "合同成立时一年期LPR四倍", "自逾期日起按当时一年期LPR",
            "2020-08-20之后新受理一审案件", "2020-08-20至返还的利息按起诉时",
            "超额不计", "新贷担保人与旧贷相同", "知道/应知借新还旧",
            "现场签前签字确认", "线上弹窗强制阅读",
            "不另收息费", "监管的披露上限与司法支持请求并非同义",
            "不是司法解释", "不是该主线", "不输出任何实时LPR",
        ):
            self.assertIn(marker, page)
        lending = (ref / "contract-types/06-lending-gift/private-lending.md").read_text()
        self.assertIn("未明资质或非该业务", lending)
        self.assertIn("本民借模板仅条件性分流", lending)
        equity = (ref / "contract-types/12-corporate-investment/equity-debt-investment.md").read_text()
        self.assertIn("固定回报或回购单一条款不决定借贷", equity)
        self.assertIn("金融借款不套民借", equity)
