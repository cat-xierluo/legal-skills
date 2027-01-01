"""Read the public contract risk and exact source; no individual adjudication."""
from datetime import date
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class SubscriptionRenewalSourceReference(unittest.TestCase):
    def test_pending_binding_contains_specific_current_source(self):
        result = inventory(as_of=date(2027, 1, 1))
        target, = [r for r in result["rows"] if r["risk"] == "重条款显著提示不足"]
        self.assertEqual(target["status"], "待核验")
        self.assertEqual(target["checked_on"], "2027-01-01")
        for marker in ("消保法第2—3、26条", "国务院令778号第10、17、50条",
                       "总局令101号", "发改价格规〔2025〕1607号第2、20、27、29条"):
            self.assertIn(marker, target["verified_scope"])
        for name, checked in (("条款并入和同意机制不稳", "2026-12-30"),
                              ("解约和腾退机制缺失", "2027-01-01")):
            row, = [r for r in result["rows"] if r["risk"] == name]
            self.assertEqual(row["checked_on"], checked)
            self.assertEqual(row["status"], "待核验")
        self.assertFalse(result["unmatched_bindings"])

    def test_synthetic_charge_conditions_distinguish_versions_and_scope(self):
        ref = ROOT / "references"
        row = next(x for x in (ref / "contract-types/07-internet/user-agreement.md").read_text().splitlines()
                   if x.startswith("| 重条款显著提示不足 |"))
        for marker in ("生活消费", "首次接受服务前", "每次扣款前",
                       "时间、金额、取消途径", "收费变化一并通知",
                       "随时取消或变更", "不合理费用", "不是当前统一前五日",
                       "实际提醒和取消路径", "不自动认定"):
            self.assertIn(marker, row)
        page = (ref / "general-contract-legal-sources.md").read_text()
        for marker in ("自动续费专项（2027-01-01 UTC）",
                       "2025-05-01", "2021-05-01", "2024-07-01",
                       "2026-04-10", "有效期5年", "旧版第18条", "现行第18条",
                       "第18条第一款", "第18条第二款", "第41条",
                       "无规定时", "三万元以下罚款", "不将该兜底上限混用于第18条第一款",
                       "第27条参照适用", "不把所有网站认定为交易平台",
                       "行政责任不等于民事退款", "实际扣款和取消证据",
                       "决定时规范已修改或废止", "不再认定违法", "不能因五日要求删除便自动认定旧案免责"):
            self.assertIn(marker, page)
