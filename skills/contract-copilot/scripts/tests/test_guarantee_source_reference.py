"""Static legal source cross-reference regression; no adjudication."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory  # noqa: E402
sys.path.pop(0)


class GuaranteeSourceReferenceTests(unittest.TestCase):
    def test_guarantee_and_pledge_scenarios_are_separate(self):
        refs = ROOT / "references/contract-types/05-guarantee"
        guarantee = (refs / "guarantee.md").read_text()
        pledge = (refs / "pledge.md").read_text()
        self.assertIn("可依法一并起诉债务人和保证人", guarantee)
        self.assertIn("除法定例外", guarantee)
        self.assertIn("第55条仅针对债权人、出质人、监管人三方协议", pledge)
        self.assertIn("其他监管结构另核", pledge)
        self.assertNotIn("第三方监管须受债权人委托且实际控制", pledge)

    def test_distinct_security_effects_and_periods(self):
        result = inventory()
        rows = {r["risk"]: r for r in result["rows"]
                if r.get("source_doc") == "guarantee-legal-sources.md"}
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows["权利质押登记或背书瑕疵"]["status"], "待核验")
        self.assertEqual(rows["占有或控制留痕不足"]["status"], "待核验")
        self.assertFalse(result["unmatched_bindings"])
        for risk, text in [
            ("流押条款或变相流押安排", "第401、410条"),
            ("流质或变相流质条款", "第428条"),
            ("登记路径和资料义务不清", "第402—404、445条"),
            ("保证期间设置不当", "第692—695条"),
            ("动产未完成有效交付", "第55条"),
        ]:
            self.assertIn(text, rows[risk]["verified_scope"])
            self.assertEqual(rows[risk]["status"], "待核验")
        source = (ROOT / "references/guarantee-legal-sources.md").read_text()
        for marker in ("法释〔2020〕15号", "法释〔2020〕28号", "第27条",
                       "不足二年", "不足六个月", "不能由此直接取得所有权",
                       "未登记不得对抗善意第三人", "仅控制账户不能替代出质登记",
                       "诉讼时效分别核对", "2021-01-01"):
            self.assertIn(marker, source)


if __name__ == "__main__":
    unittest.main()
