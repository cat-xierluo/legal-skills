"""Check project environmental approval and acceptance boundaries."""
from datetime import date
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class EpcEnvironmentalApprovalAcceptance(unittest.TestCase):
    def test_pending(self):
        result = inventory(as_of=date(2027, 1, 2))
        rows = [r for r in result["rows"] if r.get("source_doc") == "epc-environmental-approval-acceptance-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertTrue(all(r["checked_on"] == "2027-01-01" for r in rows))
        self.assertTrue(all("future_effective_on" not in r for r in rows))
        design = next(r for r in rows if r["risk"] == "设计审批和优化责任未切分")
        self.assertIn("第41号第2—5、7条", design["verified_scope"])
        self.assertIn("第16号（历史）", design["verified_scope"])
        self.assertIn("第41号（2027-01-01起施行）第2—5、7条", design["legal_basis"])
        self.assertNotIn("第16号（现行）", design["legal_basis"])
        self.assertFalse(result["unmatched_bindings"])

    def test_design_approval(self):
        ref = ROOT / "references"
        doc = (ref / "epc-environmental-approval-acceptance-legal-sources.md").read_text()
        for marker in ("2026-08-15施行", "第41号，自2027-01-01施行，同时废止第16号", "第16号为历史版本", "多个行业类别或通用工序", "按单项最高等级", "不涉及主体工程的改扩建", "经生态环境部认定", "不能仅以合同签订日", "批准超过五年才开工", "十日内书面通知建设单位审核意见", "不能仅以逾期未答复代替依法确认重新审核同意", "其他普通设计优化不当然触发此条", "https://www.mee.gov.cn/gzk/gz/202611/t20261120_1187132.shtml", "两链接的关系待人工确认"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/11-construction/epc-contract.md").read_text().splitlines() if x.startswith("| 设计审批和优化责任未切分 |"))
        self.assertIn("不以合同确认代替环评", row)

    def test_acceptance(self):
        ref = ROOT / "references"
        doc = (ref / "epc-environmental-approval-acceptance-legal-sources.md").read_text()
        for marker in ("投入生产或使用前，建设单位依法对配套污染防治设施验收", "不替代法定污染防治设施验收", "不得将合同验收等同许可证", "合同内部费用和工期分担不解除依法对外承担的责任"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/11-construction/epc-contract.md").read_text().splitlines() if x.startswith("| 竣工和性能考核标准不清 |"))
        self.assertIn("法定环保设施验收不得以合同性能考核替代", row)
