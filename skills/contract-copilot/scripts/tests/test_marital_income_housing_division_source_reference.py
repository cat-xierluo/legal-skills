"""Check marital income and housing division legal source boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class MaritalIncomeHousingDivision(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "marital-income-housing-division-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])
        self.assertTrue(any(r.get("source_doc") == "marriage-family-gift-legal-sources.md" for r in result["rows"]))

    def test_income(self):
        doc = (ROOT / "references/marital-income-housing-division-legal-sources.md").read_text()
        for marker in ("无明确有效书面夫妻财产约定", "实际取得或已明确可取得", "孳息、自然增值与其他收益", "未退休且不符合领取基本养老金条件", "婚内个人实际缴纳部分及利息"):
            self.assertIn(marker, doc)

    def test_housing_and_third_parties(self):
        doc = (ROOT / "references/marital-income-housing-division-legal-sources.md").read_text()
        for marker in ("尚未取得房屋所有权或完全所有权", "个人财产支付首付款及银行贷款", "共同还贷金额及对应增值部分", "登记于该父母名下", "直接改变原物权关系", "转让本身不使抵押权消灭", "债务转移须债权人同意", "不计算固定比例"):
            self.assertIn(marker, doc)
        row = next(x for x in (ROOT / "references/contract-types/08-marriage-family/divorce-agreement.md").read_text().splitlines() if x.startswith("| 房产分割未写到可过户层面 |"))
        self.assertIn("不把内部约定视为产权或贷款主体已变", row)
