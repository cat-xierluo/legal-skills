"""Verify the actual pending employment-contract risk and source scope."""
from datetime import date
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class EmploymentCompensationBasisReference(unittest.TestCase):
    def test_exact_pending_binding_and_unchanged_neighbors(self):
        result = inventory(as_of=date(2027, 1, 2))
        target, = [r for r in result["rows"] if r["risk"] == "经济补偿和交接安排不足"]
        self.assertEqual(target["status"], "待核验")
        self.assertEqual(target["checked_on"], "2027-01-01")
        for marker in ("劳动合同法第46—50、87、97—98条",
                       "实施条例第10、14、25、27、38条", "法释〔2020〕26号第46条", "法释〔2025〕12号第3、21条"):
            self.assertIn(marker, target["verified_scope"])
        for name in ("社保放弃和补贴替代约定违法", "关联单位交替用工及工龄认定未核"):
            prior, = [r for r in result["rows"] if r["risk"] == name]
            self.assertEqual(prior["checked_on"], "2026-12-30")
        self.assertFalse(result["unmatched_bindings"])

    def test_synthetic_branches_are_exposed_in_actual_row_and_reference(self):
        ref = ROOT / "references"
        row = next(x for x in (ref / "contract-types/09-employment/employment-contract.md").read_text().splitlines()
                   if x.startswith("| 经济补偿和交接安排不足 |"))
        for marker in ("应得工资", "不足12个月按实际工作月数",
                       "最低工资", "严格高于三倍", "12年上限", "等于三倍不适用",
                       "履行地", "注册地标准更高且有约定",
                       "非因本人原因", "已付补偿的原单位年限不重复计入", "混同用工责任不等于工龄自动合并",
                       "办结工作交接时", "15日内", "历史时点"):
            self.assertIn(marker, row)
        page = (ref / "labor-employment-legal-sources.md").read_text()
        for marker in ("经济补偿与交接专项（2027-01-01 UTC）",
                       "第14条", "履行地标准", "注册地的相应标准更高",
                       "不能仅按注册地址", "等于三倍", "不是所有劳动者12年封顶",
                       "实际工作月数", "2008-09-18", "第97条", "第25条",
                       "不能仅按起诉或仲裁日",
                       "解除或终止时出具证明", "办结工作交接时支付",
                       "不能因此扣留解除证明", "不等同第46条工龄合并", "不能据此认定第46条整体失效"):
            self.assertIn(marker, page)
