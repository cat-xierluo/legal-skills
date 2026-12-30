"""Check actual template references and bounded source inventory, not legal judgments."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class GeneralContractSourceReferenceTests(unittest.TestCase):
    def test_deposit_types_are_not_conflated(self):
        page = (ROOT / "references/general-contract-legal-sources.md").read_text()
        for marker in ("违约定金须核", "订约定金须核拒绝订约", "解约定金依约", "成立或生效定金另核"):
            self.assertIn(marker, page)
        self.assertNotIn("适用罚则须核合同目的不能实现", page)

    def test_current_and_partial_bindings(self):
        result = inventory()
        rows = [r for r in result["rows"]
                if r.get("source_doc") == "general-contract-legal-sources.md"]
        self.assertEqual(len(rows), 13)
        self.assertEqual(sum(r["status"] == "已核原文" for r in rows), 0)
        self.assertEqual(sum(r["status"] == "待核验" for r in rows), 13)
        self.assertFalse(result["unmatched_bindings"])
        named = {r["risk"]: r for r in rows}
        for name, scope in (
            ("订单成立时点不明确", "电子商务法第49—50条"),
            ("重条款显著提示不足", "民法典第496—497条"),
            ("标的权属或合法性存在瑕疵", "第19条"),
            ("单据链不完整", "第26条"),
            ("解除后费用和交接安排缺失", "第52—54条"),
            ("违约责任不区分交易阶段", "第64—66条"),
        ):
            self.assertIn(scope, named[name]["verified_scope"])
        self.assertEqual(named["重条款显著提示不足"]["status"], "待核验")

    def test_actual_reference_distinctions(self):
        refs = ROOT / "references"
        page = (refs / "general-contract-legal-sources.md").read_text()
        for marker in ("2023-12-05", "第69条", "尚未终审", "再审，不适用",
                       "符合要约条件且成功提交订单", "允许依法另有约定",
                       "未被纳入", "第497条核查实质无效",
                       "仅勾选或弹窗不自动证明", "超过损失的比例",
                       "而非合同总价", "不自动等同没收或加倍返还"):
            self.assertIn(marker, page)
        order = (refs / "contract-types/07-internet/order-agreement.md").read_text()
        self.assertNotIn("用户支付成功且商家确认/平台确认", order)
        user = (refs / "contract-types/07-internet/user-agreement.md").read_text()
        self.assertNotIn("免责、限制责任和终止条款可能被认定无效", user)
        self.assertIn("不成为合同内容；实质无效另核", user)
