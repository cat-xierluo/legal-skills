"""Check safety fee, renovation approval and effective-date boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class ConstructionSafetyFeesLeaseRenovation(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "construction-safety-fees-lease-renovation-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(any("future_effective_on" in r for r in rows))
        rechecked = [r for r in rows if r.get("checked_on") == "2027-01-01"]
        self.assertEqual(len(rechecked), 1)
        self.assertEqual(rechecked[0]["risk"], "安全责任和安全费用安排笼统")
        self.assertFalse(result["unmatched_bindings"])

    def test_safety_fee(self):
        ref = ROOT / "references"
        doc = (ref / "construction-safety-fees-lease-renovation-legal-sources.md").read_text()
        for marker in ("已完成招投标且签约", "工程开工日一个月内向承包单位支付至少50%", "分包工程开工日一个月内将该费用至少50%直接付给分包单位", "分包单位不重复提取", "不是合同总价的50%", "应急〔2026〕98号", "第60条明确2027-01-01施行", "不另设安全生产费用费率", "不直接追溯认定既往违法或合同无效"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/11-construction/construction.md").read_text().splitlines() if x.startswith("| 安全责任和安全费用安排笼统 |"))
        self.assertIn("不以合同分配免除法定职责", row)

    def test_renovation_approval(self):
        ref = ROOT / "references"
        doc = (ref / "construction-safety-fees-lease-renovation-legal-sources.md").read_text()
        for marker in ("非业主使用人装修须取得业主书面同意", "物业制止与报告职责不等于行政审批", "不把旧文件金额面积门槛直接当作通用免证标准", "特殊建设工程依法消防设计审查、消防验收", "公众聚集场所投入使用或营业前消防安全检查另核", "第44条所列活动不适用该暂行规定"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/02-lease/property-lease.md").read_text().splitlines() if x.startswith("| 装修、改造和审批责任不清 |"))
        self.assertIn("物业登记不得代替行政批准", row)
