"""Check air cargo evidence and ordinary packaging liability boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_legal_source_inventory import inventory
sys.path.pop(0)


class AirCargoDocumentPackaging(unittest.TestCase):
    def test_pending(self):
        result = inventory()
        rows = [r for r in result["rows"] if r.get("source_doc") == "air-cargo-document-packaging-legal-sources.md"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待核验" and r["level"] == "P1" for r in rows))
        self.assertFalse(result["unmatched_bindings"])

    def test_documents(self):
        ref = ROOT / "references"
        doc = (ref / "air-cargo-document-packaging-legal-sources.md").read_text()
        for marker in ("2026-07-01起施行", "旧版第114条明确正本一式三份", "不能不分时间把旧版形式", "不影响运输合同本身的存在或有效", "重量、尺寸、包装及包件数", "货物数量、体积和状况的说明并不当然构成不利于承运人的证据", "双方当面查对且在货运单注明", "托运人要求纸质凭证时应提供"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/03-service/transportation.md").read_text().splitlines() if x.startswith("| 货物描述和交接记录不完整 |"))
        self.assertIn("不得将货运单缺失直接认定运输合同无效", row)

    def test_packaging(self):
        ref = ROOT / "references"
        doc = (ref / "air-cargo-document-packaging-legal-sources.md").read_text()
        for marker in ("未经托运人同意改用其他运输方式", "无相反证据时依法推定发生于航空运输期间", "损害完全由其本人、受雇人及代理人之外的人包装不良所致", "并按其造成或促成损失的程度减免", "不进行具体运输操作指导"):
            self.assertIn(marker, doc)
        row = next(x for x in (ref / "contract-types/03-service/transportation.md").read_text().splitlines() if x.startswith("| 包装和装载责任边界不清 |"))
        self.assertIn("不以内部职责分配自动排除对外责任", row)
