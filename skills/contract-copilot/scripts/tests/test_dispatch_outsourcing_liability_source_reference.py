"""Check boundaries of dispatch and genuine contracting liability."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class DispatchOutsourcingLiability(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "dispatch-outsourcing-liability-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_dispatch(self):
        ref = ROOT / "references"
        doc = (ref / "dispatch-outsourcing-liability-legal-sources.md").read_text()
        for marker in ("用工单位给被派遣劳动者造成损害", "派遣单位与用工单位依法负连带赔偿责任", "派遣方只在包括不当选派、未依法培训等过错范围内共同承担", "双方另有约定除外", "不是一律连带", "此前已终审的再审适用当时法律和司法解释"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/09-employment/labor-dispatch.md").read_text().splitlines() if x.startswith("| 对外连带责任与内部追偿机制缺失 |"))
        self.assertIn("不将两类损害混同", row)

    def test_outsourcing(self):
        ref = ROOT / "references"
        doc = (ref / "dispatch-outsourcing-liability-legal-sources.md").read_text()
        for marker in ("定作人只在其定作、指示或选任过错范围内共同承担", "定作人先赔付超其责任的部分依法向承揽人追偿", "并非所有名为外包的服务合同均为真实承揽", "劳动合同法第94条针对违法个人承包经营招用劳动者并致劳动者受损", "行政责任亦不因内部赔偿约定当然转移"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/09-employment/business-outsourcing.md").read_text().splitlines() if x.startswith("| 风险隔离和追偿机制不足 |"))
        self.assertIn("双方依法分别承担对外责任", row)
        self.assertIn("不得免除对外责任", row)
